"""Which files nobody can send, attach or keep (P17): `file_rule.py`, one text for the ERP and for the mail server's filter, and the table in
the ERP (`rule_table.py`).

These checks fail if the two copies differ; if a locked file is missed in one of the forms people send, also in a zip; if an ordinary, a damaged
or an openable file counts as locked; if the table's page, its defaults and the code differ; or if made-up bytes hold up the reading.
"""
import base64
import contextlib
import io
import json
import random
import struct
import sys
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
from test_file_requests import Files as Made  # noqa: E402

from erpnext_drive_integrations.file_links import file_rule, incoming, kinds, programs, rule_table  # noqa: E402

office, zipped = Made.office, Made.zipped
del Made
OURS, FILTERS = ROOT / 'erpnext_drive_integrations/file_links/file_rule.py', ROOT / 'integrations/mail/filter/file_rule.py'
ALL = frozenset(file_rule.KINDS)
# Made with 7-Zip's own formats: one file "a.txt" (or "b.txt").
PLAIN_7Z = base64.b64decode('N3q8ryccAASLB7hyXwAAAAAAAAAUAAAAAAAAAHS9UKcBAARoZWxsbwDgAFAATl0AAIEzB64P4OxyY2JL5uxbXUyoi6d6oQAlIo8pjQtU6D2QKxfUiT3XItPyfncc8AmySV8P3z4ecCrCB'
                            'HLk1ueTXo8cfSr2Z1y8t4UAAAAAABcGCQEJVgAHCwEAASEhARgMUQAA')
LOCKED_7Z = base64.b64decode('N3q8ryccAARFmI7BeQAAAAAAAAAUAAAAAAAAAIHWvco0zaUDTIUuIxS4ldSqN8sLAQBkAQQGAAEJEAoBzX0yeQAHCwEAAiQG8QcBElMPPMykTkYhWI/GNvrwxNjV8SEhARgBAAwJ'
                             'BQAICgGGphA2AAAFARENAGEALgB0AHgAdAAAABQKAQDQS+ARkpndARUGAQAggICBAAAAFwYQAQlpAAcLAQABISEBGAxlAAA=')
SEALED_7Z = base64.b64decode('N3q8ryccAARum5XVgAAAAAAAAAAoAAAAAAAAAKJ2sneI6T71Zf7UyBkRav3UcJC421QdFkF7llxsZLHkpwKcVyTN16Nrise5revStG1g488Ekhet0KtlFzgOQSubbI/1LbMJeHhoGQAM'
                             'Rf1qBJSe+b5W7ev1fbrYbz5R2wqWGV/YA+TRN8xAxATwy7T+zaY4O2tVAUBSNIxTJHjNsdLi8RcGEAEJcAAHCwEAASQG8QcBElMPRqyd/cNzdc7OBEdou/IcvgxlAAA=')


def seven(*names):
    """A 7z with its list as it stands: empty files of these names."""
    text = b'\0' + b''.join((name + '\0').encode('utf-16-le') for name in names)
    data = b'\1\5' + bytes([len(names)]) + b'\x11' + bytes([len(text)]) + text + b'\0\0'
    return b"7z\xbc\xaf'\x1c\0\4" + struct.pack('<IQQI', 0, 0, len(data), zlib.crc32(data)) + data


def crowded_seven():
    """A made-up 7z with more marks of a list of names than are looked at."""
    data = b'\1' + b'\x11\0' * (file_rule.MARKS_MAX + 1)
    return b"7z\xbc\xaf'\x1c\0\4" + struct.pack('<IQQI', 0, 0, len(data), zlib.crc32(data)) + data


def rar4(*names, flags=0, main=0):
    out = file_rule.RAR4 + struct.pack('<HBHH', 0, 0x73, main, 13) + bytes(6)
    for name in names:
        out += struct.pack('<HBHH', 0, 0x74, flags | 0x8000, 32 + len(name)) + struct.pack('<IIBIIBBHI', 3, 3, 2, 0, 0, 29, 48, len(name), 0) + name.encode() + b'abc'
    return out + struct.pack('<HBHH', 0, 0x7B, 0, 7)


def rar5(*names, locked=False, sealed=False):
    def block(data):
        return bytes(4) + bytes([len(data)]) + data
    extra = b'\2\1\0' if locked else b''
    out = file_rule.RAR5 + (block(b'\4\0') if sealed else b'') + block(b'\1\0\0')
    for name in names:
        out += block(b'\2' + (b'\3' + bytes([len(extra)]) if extra else b'\2') + b'\3' + b'\0\3\0\0\0' + bytes([len(name)]) + name.encode() + extra) + b'abc'
    return out + block(b'\5\0')


def locked_zip(*names, content=b'x'):
    made = bytearray(zipped(*names, content=content))
    for mark, at in ((b'PK\3\4', 6), (b'PK\1\2', 8)):
        place = made.find(mark)
        while place >= 0:
            made[place + at] |= 1
            place = made.find(mark, place + 4)
    return bytes(made)


def opendocument(manifest):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        archive.writestr('mimetype', 'application/vnd.oasis.opendocument.text')
        archive.writestr('META-INF/manifest.xml', manifest)
    return out.getvalue()


LOCKED_XLS = office('Workbook', stream=struct.pack('<HH4s', 0x809, 4, bytes(4)) + struct.pack('<HH6s', 0x2F, 6, bytes(6)))
PLAIN_XLS = office('Workbook', stream=struct.pack('<HH4s', 0x809, 4, bytes(4)) + struct.pack('<HH', 0x0A, 0))
LOCKED_DOC = office('WordDocument', stream=b'\xec\xa5' + bytes(8) + b'\0\1')
LOCKED_PPT = office('Current User', stream=bytes(12) + b'\xdf\xc4\xd1\xf3')
LOCKED_PDF = b'%PDF-1.7\n1 0 obj <<>> endobj trailer <</Root 1 0 R /Encrypt 5 0 R>>'


class TheRule(unittest.TestCase):
    def kind(self, content, name='plan.dat', refused=ALL, **more):
        found = file_rule.look(io.BytesIO(content), [name], refused, **more)
        return found and found.kind

    def test_one_text_in_two_places(self):
        self.assertEqual(OURS.read_text(encoding='utf-8'), FILTERS.read_text(encoding='utf-8'), 'change one and copy it over the other')

    def test_what_is_locked(self):
        for name, content, kind in (
                ('a.zip', locked_zip('a.pdf'), 'locked_archive'), ('a.zip', zipped('b.zip', content=locked_zip('a.pdf')), 'locked_archive'),
                ('a.zip', locked_zip('a.pdf')[:-22], 'locked_archive'),
                ('a.7z', LOCKED_7Z, 'locked_archive'), ('a.7z', SEALED_7Z, 'locked_archive'), ('a.pdf', LOCKED_7Z, 'locked_archive'),
                ('a.zip', zipped('a.7z', content=LOCKED_7Z), 'locked_archive'),
                ('a.rar', rar4('a.pdf', flags=4), 'locked_archive'), ('a.rar', rar4(main=0x80), 'locked_archive'),
                ('a.rar', rar5('a.pdf', locked=True), 'locked_archive'), ('a.rar', rar5(sealed=True), 'locked_archive'),
                ('a.docx', office('EncryptedPackage', 'EncryptionInfo'), 'locked_office'), ('a.xls', LOCKED_XLS, 'locked_office'), ('a.doc', LOCKED_DOC, 'locked_office'),
                ('a.ppt', LOCKED_PPT, 'locked_office'), ('a.zip', zipped('a.docx', content=office('EncryptedPackage')), 'locked_office'),
                ('a.odt', opendocument('<manifest:encryption-data manifest:checksum="x"/>'), 'locked_office'),
                ('a.pdf.gpg', b'x', 'locked_other'), ('a.txt', b'-----BEGIN PGP MESSAGE-----', 'locked_other'), ('a.dat', b'age-encryption.org/v1\n', 'locked_other'),
                ('a.bin', b'Salted__12345678', 'locked_other')):
            self.assertEqual(self.kind(content, name, file_rule.DEFAULT), kind, (name, kind))
            self.assertEqual(self.kind(content, name, {kind}), kind, (name, 'this alone'))
            self.assertIsNone(self.kind(content, name, file_rule.DEFAULT - {kind}), (name, 'allowed'))

    def test_what_is_not_locked(self):
        for name, content in (
                ('a.zip', zipped('a.pdf', 'b.docx')), ('a.7z', PLAIN_7Z), ('a.7z', seven('a.pdf')), ('a.rar', rar4('a.pdf')), ('a.rar', rar5('a.pdf')),
                ('a.doc', office('WordDocument', stream=b'\xec\xa5' + bytes(10))), ('a.xls', PLAIN_XLS), ('a.docx', zipped('[Content_Types].xml', 'word/document.xml')),
                ('a.odt', opendocument('<manifest:file-entry/>')), ('a.asc', b'-----BEGIN PGP SIGNATURE-----'), ('a.txt', b'PK'), ('a.txt', b''),
                ('a.zip', b'PK\3\4broken'), ('a.7z', b"7z\xbc\xaf'\x1c"), ('a.rar', b'Rar!\x1a\7\0'), ('a.rar', b'Rar!\x1a\7\1\0'), ('a.doc', file_rule.OLE), ('a.doc', file_rule.OLE + bytes(600))):
            self.assertIsNone(self.kind(content, name), name)

    def test_a_locked_pdf_passes_unless_the_table_refuses_it(self):
        for name, content in (('a.pdf', LOCKED_PDF), ('a.zip', zipped('a.pdf', content=LOCKED_PDF + bytes(5000)))):
            self.assertIsNone(self.kind(content, name, file_rule.DEFAULT))
            self.assertEqual([self.kind(content, name), self.kind(content, name, {'locked_pdf'})], ['locked_pdf'] * 2)
        self.assertIsNone(self.kind(b'%PDF-1.7 how to /Encrypt a file'))

    def test_macros_pass_unless_the_table_refuses_them(self):
        for name, content in (('a.docx', zipped('word/vbaProject.bin')), ('a.xlsx', zipped('xl/macrosheets/sheet1.xml')), ('a.docm', b'x'),
                              ('a.docx', zipped('[Content_Types].xml', content=b'application/vnd.ms-word.document.macroEnabled.main+xml')),
                              ('a.doc', office('WordDocument', 'Macros')), ('a.zip', zipped('a.xlsm')), ('a.zip', zipped('a.doc', content=office('WordDocument', 'Macros')))):
            self.assertIsNone(self.kind(content, name, file_rule.DEFAULT), name)
            self.assertEqual([self.kind(content, name), self.kind(content, name, {'macro'})], ['macro'] * 2, name)

    def test_programs_come_first_and_count_by_name_in_a_7z_and_a_rar(self):
        for name, content in (('a.zip', locked_zip('a.exe')), ('a.7z', seven('a.pdf', 'setup.exe')), ('a.rar', rar4('b/run.bat')), ('a.rar', rar5('a.pdf', 'x.js')),
                              ('a.zip', zipped('a.rar', content=rar5('a.ps1') + bytes(5000))), ('a.exe', b'x')):
            for refused in (file_rule.DEFAULT, {'program'}):
                self.assertEqual(self.kind(content, name, refused), 'program', (name, refused))
            self.assertNotEqual(self.kind(content, name, file_rule.DEFAULT - {'program'}), 'program', name)
        self.assertIsNone(self.kind(seven('Site list www.example.com')), 'the end of an address')
        self.assertEqual(self.kind(b'x', 'a.DWG', more=['dwg']), 'program')
        self.assertIsNone(self.kind(b'x', 'a.dwg'))

    def test_a_limit_is_told(self):
        for content, more in ((zipped('a.zip', content=zipped('b.zip', content=zipped('c.zip', content=zipped('d.zip', content=zipped('e.txt'))))), {}),
                              (zipped(*(f'{n}.txt' for n in range(50))), {'names': 20}), (zipped('a.zip', content=zipped('b.txt', content=bytes(9000))), {'one': 5000})):
            for refused in (file_rule.DEFAULT, file_rule.DEFAULT - {'program'}):
                room = programs.Room(**more)
                self.assertIsNone(file_rule.look(io.BytesIO(content), ['a.zip'], refused, room))
                self.assertTrue(room.unseen, more)

    def test_what_could_not_be_checked_is_never_allowed(self):
        """Memory that runs out at one file in a zip, or a list with too many marks; what is refused beside it still has its own answer."""
        real = programs._begins

        def short(source, entry, most):
            if entry.filename == 'a.pdf':
                raise MemoryError
            return real(source, entry, most)
        with mock.patch.object(programs, '_begins', short):
            for refused in (file_rule.DEFAULT, {'program'}, {'locked_archive'}, {'macro'}):
                with self.assertRaises(file_rule.Unchecked) as raised:
                    file_rule.look(io.BytesIO(zipped('a.pdf', 'b.txt')), ['a.zip'], refused)
                self.assertEqual(str(raised.exception), 'memory')
            self.assertEqual(self.kind(zipped('a.pdf', 'b.exe')), 'program')
            self.assertIsNone(file_rule.look(io.BytesIO(zipped('b.txt')), ['a.zip'], file_rule.DEFAULT))
        with mock.patch.object(programs, 'program', side_effect=MemoryError), self.assertRaises(file_rule.Unchecked):
            file_rule.look(io.BytesIO(b'x'), ['a.txt'])
        room, crowded = programs.Room(), crowded_seven()
        for _ in range(2):
            with self.assertRaisesRegex(file_rule.Unchecked, 'marks'):
                file_rule.look(io.BytesIO(crowded), ['a.7z'], file_rule.DEFAULT, room)
        self.assertIsNone(file_rule.look(io.BytesIO(b'x'), ['a.txt'], file_rule.DEFAULT, room), 'the next file with the same room')
        self.assertIsNone(file_rule.look(io.BytesIO(crowded), ['a.7z'], file_rule.LOCKED), 'its names count only where programs are refused')

    def test_the_erp_says_so(self):
        with mock.patch.object(rule_table, 'settings', lambda: {**rule_table.FIELDS, 'more_programs': ''}), \
                mock.patch('erpnext_drive_integrations.file_links.service.refuse', side_effect=PermissionError) as refuse:
            for place in rule_table.PLACES:
                with self.assertRaises(PermissionError):
                    rule_table.check(place, io.BytesIO(crowded_seven()), 'a.7z')
                refuse.assert_called_with("This file can't be checked. Send it another way.", 'not_scanned')
            with mock.patch.object(file_rule, 'look', side_effect=file_rule.Unchecked('memory')), self.assertRaises(PermissionError):
                rule_table.check('mail', io.BytesIO(b'x'), 'a.7z')
            refuse.assert_called_with('The file could not be checked. Try again later.', 'not_scanned')

    def test_every_kind_of_open_file_is_read(self):
        for content in (locked_zip('a.pdf'), office('EncryptedPackage'), LOCKED_PDF, LOCKED_7Z):
            with tempfile.TemporaryFile() as real, tempfile.SpooledTemporaryFile(max_size=10) as spool:
                for stream in (real, spool):
                    stream.write(content)
                    self.assertIsNotNone(file_rule.look(stream, ['a'], ALL))

    def test_made_up_bytes_raise_nothing_and_hold_nothing_up(self):
        dice, good = random.Random(5), [locked_zip('a.pdf'), zipped('a.odt', content=opendocument('x')), PLAIN_7Z, LOCKED_7Z, SEALED_7Z, seven('a.pdf'),
                                        rar4('a.pdf', 'b.pdf'), rar5('a.pdf', locked=True), LOCKED_XLS, LOCKED_DOC]
        for turn in range(3000):
            made = bytearray(dice.choice(good))
            for _ in range(dice.randrange(1, 6)):
                made[dice.randrange(6, len(made))] = dice.choice((0, 1, 0x7F, 0x80, 0xFF, dice.randrange(256)))
            begin = time.perf_counter()
            file_rule.look(io.BytesIO(bytes(made)), ['a.dat'], ALL)
            self.assertLess(time.perf_counter() - begin, 1, (turn, bytes(made[:80])))
        size = 8 << 20
        for name, made in (('names', b"7z\xbc\xaf'\x1c\0\4" + struct.pack('<IQQI', 0, 0, size, 0) + b'\1' + b'\x11\xc1\x01\0\0' * (size // 5)),
                           ('loop', file_rule.RAR5 + bytes(4) + b'\3\1\0\0' + b'\0' * size), ('blocks', file_rule.RAR4 + struct.pack('<HBHH', 0, 0x75, 0, 7) * (size // 7)),
                           ('pdf', b'%PDF-' + b'/Encrypt ' * (size // 9)), ('pdf spaces', b'%PDF-/Encrypt' + b' ' * size)):
            begin = time.perf_counter()
            with self.assertRaises(file_rule.Unchecked) if name == 'names' else contextlib.nullcontext():
                file_rule.look(io.BytesIO(made), ['a.dat'], ALL)
            self.assertLess(time.perf_counter() - begin, 3, name)


class TheTable(unittest.TestCase):
    PAGE = json.loads((ROOT / 'erpnext_drive_integrations/file_links/doctype/file_rule/file_rule.json').read_text(encoding='utf-8'))

    def test_the_page_has_every_box_with_the_default_of_the_code(self):
        fields = {f['fieldname']: f for f in self.PAGE['fields']}
        self.assertEqual(self.PAGE['field_order'], list(fields))
        self.assertEqual({name: f['default'] for name, f in fields.items() if f['fieldtype'] == 'Select'}, rule_table.FIELDS)
        for kind in file_rule.KINDS:
            self.assertEqual(fields['section_' + kind]['label'], rule_table.LABELS[kind])
            for place, label in rule_table.PLACES.items():
                box = fields[rule_table.field(kind, place)]
                self.assertEqual((box['label'], box['options'].split('\n')), (label, list(rule_table.CHOICES)))
        self.assertEqual(set(rule_table.PLACES), set(file_rule.PLACES))
        self.assertEqual([(p['role'], p['write']) for p in self.PAGE['permissions']], [('System Manager', 1)])

    def test_an_empty_or_odd_box_has_its_default_and_each_place_its_own(self):
        values = rule_table.settings({'program_chat': 'Allowed', 'locked_pdf_mail': 'Refused', 'macro_mail': 'x', 'more_programs': ' .DWG\n\niso\ndwg'})
        self.assertEqual(rule_table.refused('mail', values), file_rule.DEFAULT | {'locked_pdf'})
        self.assertEqual(rule_table.refused('chat', values), file_rule.DEFAULT - {'program'})
        self.assertEqual(rule_table.more(values), ['dwg', 'iso'])
        with mock.patch.object(rule_table, 'settings', lambda: values):
            self.assertEqual(rule_table.names_refused('chat'), [])
            names = rule_table.names_refused('mail')
        self.assertTrue({'exe', 'dwg', *programs.KINDS} <= set(names))

    def test_what_the_page_refuses(self):
        self.assertEqual(rule_table.checked({})['program_mail'], 'Refused')
        for wrong in ({'program_mail': 'Maybe'}, {'more_programs': 'a b'}, {'more_programs': 'tar.gz'}, {'more_programs': 'x' * 13}, {'more_programs': '\n'.join(f'e{n}' for n in range(101))}):
            with self.assertRaises(ValueError):
                rule_table.checked(wrong)

    def test_every_kind_has_a_code_and_a_sentence(self):
        for kind in file_rule.KINDS:
            self.assertTrue(rule_table.CODES[kind] and file_rule.text(kind) and rule_table.LABELS[kind])
        self.assertIsNone(file_rule.text('x'))


class WhatWasRefusedBefore(unittest.TestCase):
    """The table took the place of the chat's list of endings, of the look at the first bytes of a file put into a mail, and of the arriving
    mail's own switch. None of them refused anything that passes now, with the table as it ships."""
    CHAT_LIST = 'apk bat cmd com dll exe hta jar js lnk msi ps1 scr sh vbs'.split()

    def test_the_chats_list(self):
        with mock.patch.object(rule_table, 'settings', lambda: {**rule_table.FIELDS, 'more_programs': ''}):
            for place in ('chat', 'mail'):
                self.assertEqual(set(self.CHAT_LIST) - set(rule_table.names_refused(place)), set(), place)

    def test_the_first_bytes_of_a_file_put_into_a_mail(self):
        with mock.patch.object(rule_table, 'settings', lambda: {**rule_table.FIELDS, 'more_programs': ''}):
            for start in kinds.PROGRAM:
                found = rule_table.look('mail', io.BytesIO(start + b' made up'), 'Plan.pdf', sending=True)
                self.assertEqual(found and found.kind, 'program', start)
            self.assertIsNone(rule_table.look('mail', io.BytesIO(b'#!/bin/sh begins it'), 'notes.txt'), 'an arriving one, as before')
        with mock.patch.object(rule_table, 'settings', lambda: {**rule_table.FIELDS, 'program_mail': 'Allowed', 'more_programs': ''}):
            self.assertIsNone(rule_table.look('mail', io.BytesIO(b'MZ made up'), 'Plan.pdf', sending=True))

    def test_as_much_is_unpacked(self):
        seen = []
        with mock.patch.object(rule_table, 'settings', lambda: {**rule_table.FIELDS, 'more_programs': ''}), \
                mock.patch.object(rule_table.file_rule, 'look', lambda source, names, refused, room, more: seen.append((room.names, room.bytes, room.one))):
            rule_table.look('mail', io.BytesIO(b''), 'a')
        self.assertEqual(seen, [(20000, incoming.UNPACKED_MAX, incoming.ENTRY_MAX)])


def older(mb, what):
    """An older Office file of so many MB whose tables name all of it as the list of its folders, or as 'small' streams; 'names': that list is full."""
    size = 512
    n = (mb << 20) // size
    per = size // 4
    tables = (n + per - 1) // per
    more = max(0, (tables - 109 + per - 2) // (per - 1))
    data, fat, folder, last = bytearray(size * (n + 1)), [0xFFFFFFFF] * (tables * per), more + tables, n - 1
    fat[:more], fat[more:folder], fat[folder:last], fat[last] = [0xFFFFFFFC] * more, [0xFFFFFFFD] * tables, range(folder + 1, last + 1), 0xFFFFFFFE
    lists = [*range(more, folder)] + [0xFFFFFFFF] * 109
    data[:8], data[24:32] = bytes.fromhex('d0cf11e0a1b11ae1'), struct.pack('<HHHH', 62, 3, 0xFFFE, 9)
    data[44:512] = struct.pack('<117I', tables, folder, 0, 4096, folder if what == 'small' else 0xFFFFFFFE, 1, 0 if more else 0xFFFFFFFE, more, *lists[:109])
    for i in range(more):
        part = (lists[109 + i * (per - 1):][:per - 1] + [0xFFFFFFFF] * per)[:per - 1]
        data[(i + 1) * size:(i + 2) * size] = struct.pack(f'<{per}I', *part, i + 1 if i + 1 < more else 0xFFFFFFFE)
    data[(more + 1) * size:(folder + 1) * size] = struct.pack(f'<{tables * per}I', *fat)
    if what == 'names':
        one = 'x'.encode('utf-16-le').ljust(64, b'\0') + struct.pack('<HB', 4, 2) + bytes(61)
        room = len(data) - (folder + 1) * size
        data[(folder + 1) * size:] = (one * (room // 128 + 1))[:room]
    return bytes(data)


class Limits(unittest.TestCase):
    def test_an_older_office_file_is_looked_at_with_little_memory(self):
        import tracemalloc
        for what in ('chain', 'small', 'names'):
            data = older(16, what)
            tracemalloc.start()
            found = file_rule.look(io.BytesIO(data), ['a.doc'], frozenset(file_rule.KINDS))
            peak = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            self.assertIsNone(found, what)
            self.assertLess(peak, 32 << 20, what)      # 24 MB for the longest list of folders it reads, however large the file
            if what == 'names':
                with self.assertRaises(ValueError):
                    file_rule.Ole(data)


if __name__ == '__main__':
    unittest.main()
