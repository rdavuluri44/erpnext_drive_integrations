"""Which files Drive's own page does not upload (P17): the rule in `integrations/drive/workspace.js` and the one in `file_rule.py` answer the
same for the same files, and the page leaves the refused files out and sends the others. Runs the script's block in Node."""
import io
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]
import test_file_rule as made  # noqa: E402

from erpnext_drive_integrations.file_links import file_rule, programs  # noqa: E402

SCRIPT = (ROOT / 'integrations/drive/workspace.js').read_text(encoding='utf-8')
BLOCK = SCRIPT[SCRIPT.index('/* P17 (owner, 1 January 2027'):]
office, zipped = made.office, made.zipped


def packed_seven(*names, locked=False, two=False):
    """A 7z whose list is packed with LZMA or, as newer programs write it, with LZMA2."""
    import lzma

    def number(value):
        return bytes([0x80 | value >> 8, value & 255]) if value < 1 << 14 else bytes([0xE0 | value >> 24]) + (value & 0xFFFFFF).to_bytes(3, 'little')
    text = b'\0' + b''.join((name + '\0').encode('utf-16-le') for name in names)
    plain = b'\1' + (b'\x24\x06\xf1\x07\x01' if locked else b'') + b'\5' + number(len(names)) + b'\x11' + number(len(text)) + text + b'\0\0'
    how = {'id': lzma.FILTER_LZMA2} if two else {'id': lzma.FILTER_LZMA1, 'lc': 3, 'lp': 0, 'pb': 2}
    data = lzma.LZMACompressor(lzma.FORMAT_RAW, filters=[{**how, 'dict_size': 1 << 20}])
    data = data.compress(plain) + data.flush()
    coder = b'\x21\x21\1\x18' if two else b'\x23\3\1\1\5\x5d\0\0\x10\0'
    head = b'\x17\6\0\1\x09' + number(len(data)) + b'\0\7\x0b\1\0\1' + coder + b'\x0c' + number(len(plain)) + b'\0\0'
    return b"7z\xbc\xaf'\x1c\0\4" + struct.pack('<IQQI', 0, len(data), len(head), zlib.crc32(head)) + data + head


def odd_ways(two):
    """A list packed in a way no program writes: more of the byte before counts than the packing allows."""
    data = bytearray(packed_seven(*(f'plan {n}.pdf' for n in range(60)), 'x.exe', two=two))
    place = 32 + 5 if two else data.rindex(b'\x23\3\1\1\5\x5d') + 5      # in the first piece, or in the head
    assert data[place] == 0x5d
    data[place] = 8 + 9 * 4
    return bytes(data)


def long_list(*more):
    """Names for a list of several pieces of LZMA2: 64 KB packed is the most in one."""
    import hashlib
    return [f'{hashlib.sha256(bytes([n >> 8, n & 255])).hexdigest()}.pdf' for n in range(3000)] + [f'plan {n}.pdf' for n in range(900)] + list(more)


CASES = [
    ('a.zip', made.locked_zip('a.pdf')), ('a.zip', zipped('b.zip', content=made.locked_zip('a.pdf'))), ('a.7z', made.LOCKED_7Z), ('a.7z', made.SEALED_7Z),
    ('a.pdf', made.LOCKED_7Z), ('a.zip', zipped('a.7z', content=made.LOCKED_7Z)), ('a.rar', made.rar4('a.pdf', flags=4)), ('a.rar', made.rar4(main=0x80)),
    ('a.rar', made.rar5('a.pdf', locked=True)), ('a.rar', made.rar5(sealed=True)), ('a.docx', office('EncryptedPackage', 'EncryptionInfo')),
    ('a.xls', made.LOCKED_XLS), ('a.doc', made.LOCKED_DOC), ('a.ppt', made.LOCKED_PPT), ('a.zip', zipped('a.docx', content=office('EncryptedPackage'))),
    ('a.odt', made.opendocument('<manifest:encryption-data manifest:checksum="x"/>')), ('a.pdf.gpg', b'x'), ('a.txt', b'-----BEGIN PGP MESSAGE-----'),
    ('a.dat', b'age-encryption.org/v1\n'), ('a.bin', b'Salted__12345678'),
    ('a.zip', zipped('a.pdf', 'b.docx')), ('a.7z', made.PLAIN_7Z), ('a.7z', made.seven('a.pdf')), ('a.rar', made.rar4('a.pdf')), ('a.rar', made.rar5('a.pdf')),
    ('a.doc', office('WordDocument', stream=b'\xec\xa5' + bytes(10))), ('a.xls', made.PLAIN_XLS), ('a.odt', made.opendocument('<manifest:file-entry/>')),
    ('a.asc', b'-----BEGIN PGP SIGNATURE-----'), ('a.txt', b'PK'), ('a.txt', b''), ('a.zip', b'PK\3\4broken'), ('a.7z', b"7z\xbc\xaf'\x1c"),
    ('a.rar', b'Rar!\x1a\7\0'), ('a.rar', b'Rar!\x1a\7\1\0'), ('a.doc', file_rule.OLE), ('a.doc', file_rule.OLE + bytes(600)),
    ('a.pdf', made.LOCKED_PDF), ('a.zip', zipped('a.pdf', content=made.LOCKED_PDF + bytes(5000))), ('a.docx', zipped('word/vbaProject.bin')), ('a.docm', b'x'),
    ('a.xlsx', zipped('xl/macrosheets/sheet1.xml')), ('a.docx', zipped('[Content_Types].xml', content=b'x macroEnabled.main+xml')), ('a.DWG', b'x'),
    ('a.doc', office('WordDocument', 'Macros')), ('a.zip', zipped('a.xlsm')), ('a.zip', zipped('a.doc', content=office('WordDocument', 'Macros'))),
    ('a.zip', made.locked_zip('a.exe')), ('a.7z', made.seven('a.pdf', 'setup.exe')), ('a.rar', made.rar4('b/run.bat')), ('a.rar', made.rar5('a.pdf', 'x.js')),
    ('a.zip', zipped('a.rar', content=made.rar5('a.ps1') + bytes(5000))), ('a.exe', b'x'), ('A.EXE. ', b'x'), ('a%2Eexe', b'x'), ('a.exe.txt', b'x'), ('exe', b'x'),
    ('photo.jpg', b'MZ' + bytes(80)), ('MZ.txt', b'MZ is a name'), ('a.zip', zipped('photo.jpg', content=b'\x7fELF' + bytes(50))), ('Site list www.example.com', b'text'),
    ('tool.com', b'text'), ('plan.com', b'%PDF-1.7'), ('a.url', b'[InternetShortcut]\r\nURL=https://example.com'), ('a.url', b'[InternetShortcut]\r\nURL=file:///c:/x'),
    ('a.zip', zipped('a.url', content=b'URL=file://x/y')), ('a.odt', zipped('mimetype', 'Scripts/python/a.py')), ('a.zip', zipped('a.zip', content=zipped('b.zip', content=zipped('c.exe')))),
    ('a.zip', b'before' + zipped('c.exe')), ('a.zip', zipped(*(f'{n}.txt' for n in range(300)))),
    ('a.7z', packed_seven(*(f'folder {n % 7}/drawing {n}.pdf' for n in range(60)))), ('a.7z', packed_seven(*(f'plan {n}.pdf' for n in range(60)), 'x.exe')),
    ('a.7z', packed_seven(*(f'plan {n}.pdf' for n in range(60)), locked=True)),
    *(('a.7z', packed_seven(*names, two=True, locked=locked)) for names, locked in (
        ([f'plan {n}.pdf' for n in range(60)], False), ([f'plan {n}.pdf' for n in range(60)] + ['x.exe'], False), ([f'plan {n}.pdf' for n in range(60)], True),
        (long_list(), False), (long_list('x.exe'), False))),
    ('a.7z', packed_seven(*long_list('x.exe'))), ('a.7z', odd_ways(False)), ('a.7z', odd_ways(True))]
TABLES, MORE = [None, sorted(file_rule.KINDS), ['program'], [], *([kind] for kind in file_rule.KINDS if kind != 'program')], ['dwg']
RUN = r'''
const fs=require('fs'),[,,block,cases]=process.argv,added=[],said=[];let cleared=0;
const uppy={addFiles:l=>{added.push(l.map(x=>x.name));}},service={uppy,clearInputs:()=>{cleared++;}},pinia={_s:new Map([['messages',{showErrorMessage:m=>{said.push(m);}}]])};
globalThis.window=globalThis;globalThis.document={getElementById:()=>({__vue_app__:{config:{globalProperties:{$uppyService:service,$pinia:pinia}}}})};
(0,eval)(fs.readFileSync(block,'utf8'));
(async()=>{const rule=window.__cloudFileRule,tables=JSON.parse(fs.readFileSync('tables.json','utf8')),out=[];for(const[name,data]of JSON.parse(fs.readFileSync(cases,'utf8'))){const one=new Blob([Buffer.from(data,'base64')]),answers=[];for(const t of tables)answers.push(await rule.look(one,name,t));out.push(answers);}
 const file=(name,text)=>new File([text],name);
 await uppy.addFiles([file('a.txt','x'),file('b.exe','x'),{name:'c.gpg',data:new Blob(['x']),meta:{relativePath:'f/c.gpg'}},{name:'d.txt',data:new Blob(['x'])},{name:'far.exe',isRemote:true}]);
 await uppy.addFiles([file('b.exe','x')]);
 /* Inside the Desk: the table it answers counts, and a strange answer does not. */
 const ears=new Set(),desk='https://erp.example.com';let says={refused:['macro'],more:[]};
 globalThis.addEventListener=(_,f)=>{ears.add(f);};globalThis.removeEventListener=(_,f)=>{ears.delete(f);};globalThis.self=globalThis;globalThis.top={};
 globalThis.parent={postMessage(d,to){if(to!==desk)return;for(const f of[...ears]){f({origin:'https://else.example.com',source:parent,data:{source:'cloud-desk',type:'file-rule',id:d.id,refused:[],more:[]}});f({origin:desk,source:parent,data:{source:'cloud-desk',type:'file-rule',id:d.id,...says}});}}};
 await uppy.addFiles([file('b.exe','x'),file('m.docm','x')]);says={refused:'all'};await uppy.addFiles([file('b.exe','x'),file('m.docm','x')]);
 console.log(JSON.stringify({texts:Object.fromEntries(tables[1].refused.map(k=>[k,rule.text(k)])),out,added,said,cleared}));})();
'''


@unittest.skipUnless(shutil.which('node'), 'needs Node')
class DrivePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import base64
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / 'block.js').write_text(BLOCK, encoding='utf-8')
            (folder / 'run.cjs').write_text(RUN, encoding='utf-8')
            (folder / 'cases.json').write_text(json.dumps([(n, base64.b64encode(c).decode()) for n, c in CASES]), encoding='utf-8')
            (folder / 'tables.json').write_text(json.dumps([None if t is None else {'refused': sorted(t), 'more': MORE} for t in TABLES]), encoding='utf-8')
            done = subprocess.run([shutil.which('node'), 'run.cjs', 'block.js', 'cases.json'], cwd=folder, capture_output=True, text=True, encoding='utf-8', timeout=120)
        assert not done.returncode, done.stderr
        cls.answer = json.loads(done.stdout)

    def test_the_page_answers_as_the_server_does(self):
        seen = set()
        for (name, content), answers in zip(CASES, self.answer['out'], strict=True):
            for table, kind in zip(TABLES, answers, strict=True):
                found = file_rule.look(io.BytesIO(content), [name], file_rule.DEFAULT if table is None else frozenset(table), more=MORE if table else ())
                self.assertEqual(kind, found.kind if found else '', (name, content[:40], table))
                seen.add(kind)
        self.assertEqual(seen, {*file_rule.KINDS, ''})
        self.assertEqual([self.answer['texts'][kind] for kind in file_rule.KINDS], [file_rule.text(kind) for kind in file_rule.KINDS])

    def test_refused_files_stay_and_the_others_go(self):
        self.assertEqual(self.answer['added'], [['a.txt', 'd.txt', 'far.exe'], ['b.exe'], ['m.docm']])
        self.assertEqual(self.answer['said'], [{'title': file_rule.PROGRAM_TEXT, 'desc': 'b.exe'}, {'title': file_rule.LOCKED_TEXT, 'desc': 'c.gpg'},
                                               {'title': file_rule.PROGRAM_TEXT, 'desc': 'b.exe'}, {'title': file_rule.MACRO_TEXT, 'desc': 'm.docm'},
                                               {'title': file_rule.PROGRAM_TEXT, 'desc': 'b.exe'}])
        self.assertEqual(self.answer['cleared'], 1)


class EachRefusalAlone(unittest.TestCase):
    """No refusal leans on another one: a table refuses a file exactly when one of its refusals alone does, and names one of these."""

    def test_every_table_over_every_file(self):
        import importlib.util
        import itertools
        folder = ROOT / 'integrations/mail/filter'
        with mock.patch.object(sys, 'path', [str(folder), *sys.path]):
            spec = importlib.util.spec_from_file_location('filters_file_rule', folder / 'file_rule.py')
            filters = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(filters)
        self.assertEqual(Path(filters.programs.__file__).parent, folder)
        tables = [frozenset(some) for n in range(len(file_rule.KINDS) + 1) for some in itertools.combinations(file_rule.KINDS, n)]
        seen = set()
        for copy in (file_rule, filters):
            for name, content in CASES:
                said = {table: getattr(copy.look(io.BytesIO(content), [name], table), 'kind', None) for table in tables}
                alone = {kind for kind in file_rule.KINDS if said[frozenset((kind,))]}
                seen |= alone
                for table, kind in said.items():
                    with self.subTest(copy=copy.__name__, name=name, begins=content[:20], table=sorted(table)):
                        self.assertIn(kind, (alone & table) or {None})
        self.assertEqual(seen, set(file_rule.KINDS))


class SameLists(unittest.TestCase):
    def test_the_same_endings(self):
        self.assertEqual(tuple(re.search(r"KINDS=new Set\('([^']+)'", BLOCK)[1].split()), programs.KINDS)


if __name__ == '__main__':
    unittest.main()
