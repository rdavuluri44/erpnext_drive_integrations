"""Which files nobody can send, attach or keep (P17): `file_rule.py`, one text for the ERP and for the mail server's filter, and the table in
the ERP (`rule_table.py`).

These checks fail if the two copies differ; if a locked file is missed in one of the forms people send, also in a zip; if an ordinary, a damaged
or an openable file counts as locked; if the table's page, its defaults and the code differ; or if made-up bytes hold up the reading.
"""
import base64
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

from erpnext_drive_integrations.file_links import file_rule, programs, rule_table  # noqa: E402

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
            self.assertEqual(self.kind(content, name), 'locked_pdf')
        self.assertIsNone(self.kind(b'%PDF-1.7 how to /Encrypt a file'))

    def test_macros_pass_unless_the_table_refuses_them(self):
        for name, content in (('a.docx', zipped('word/vbaProject.bin')), ('a.xlsx', zipped('xl/macrosheets/sheet1.xml')), ('a.docm', b'x'),
                              ('a.docx', zipped('[Content_Types].xml', content=b'application/vnd.ms-word.document.macroEnabled.main+xml')),
                              ('a.doc', office('WordDocument', 'Macros')), ('a.zip', zipped('a.xlsm')), ('a.zip', zipped('a.doc', content=office('WordDocument', 'Macros')))):
            self.assertIsNone(self.kind(content, name, file_rule.DEFAULT), name)
            self.assertEqual(self.kind(content, name), 'macro', name)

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
        self.assertTrue({'exe', 'dwg'} <= set(names) and not {'com', 'pl', 'run'} & set(names))

    def test_what_the_page_refuses(self):
        self.assertEqual(rule_table.checked({})['program_mail'], 'Refused')
        for wrong in ({'program_mail': 'Maybe'}, {'more_programs': 'a b'}, {'more_programs': 'x' * 13}, {'more_programs': '\n'.join(f'e{n}' for n in range(101))}):
            with self.assertRaises(ValueError):
                rule_table.checked(wrong)

    def test_every_kind_has_a_code_and_a_sentence(self):
        for kind in file_rule.KINDS:
            self.assertTrue(rule_table.CODES[kind] and file_rule.text(kind) and rule_table.LABELS[kind])
        self.assertIsNone(file_rule.text('x'))


if __name__ == '__main__':
    unittest.main()
