"""Which files nobody can send, attach or keep, the same in Mail, Chat, Drive and Documents (P17). Standard library only.

This file stands twice, word for word: here for the ERP and in `integrations/mail/filter/` for the mail server's filter, which runs
without the ERP. `tests/test_file_rule.py` keeps the two equal. What a program is stands in `programs.py`.

`look` names the first thing in a file that the table refuses. `DEFAULT` is the table as it ships; the one in force is the ERP's page
"File Rule" (`rule_table.py`). Viruses are not in it: nobody can allow one.

A file counts as locked only when it says so itself. A damaged one is not locked; it goes the way of every other file.
"""
import io
import mmap
import re
import struct
import sys
from array import array
from collections import namedtuple

try:
    from . import programs
except ImportError:         # beside the mail server there is no package
    import programs

PROGRAM, MACRO, ARCHIVE, OFFICE, OTHER, PDF = KINDS = ('program', 'macro', 'locked_archive', 'locked_office', 'locked_other', 'locked_pdf')
LOCKED = (ARCHIVE, OFFICE, OTHER, PDF)
PLACES = ('mail', 'chat', 'drive', 'documents')
DEFAULT = frozenset((PROGRAM, ARCHIVE, OFFICE, OTHER))       # refused; macros and locked PDFs may pass
PROGRAM_TEXT = 'Programs are not allowed.'
LOCKED_TEXT = 'Locked files are not allowed. Unlock it and attach it again.'
MACRO_TEXT = 'Files with macros are not allowed.'
UNCHECKED_TEXT = "This file can't be checked. Send it another way."

OLE, ZIP = programs.OLE, programs.ZIP
SEVEN, RAR4, RAR5 = b"7z\xbc\xaf'\x1c", b'Rar!\x1a\x07\0', b'Rar!\x1a\x07\1\0'
_CONTAINERS = (OLE, ZIP, SEVEN, RAR4, RAR5)
_SEALED = (b'-----BEGIN PGP MESSAGE-----', b'age-encryption.org/v1', b'-----BEGIN AGE ENCRYPTED FILE-----', b'Salted__')
SEALED_ENDINGS = ('gpg', 'pgp', 'axx', 'aes')
MACRO_ENDINGS = tuple('docm dotm xlsm xltm xlam xlsb pptm potm ppsm ppam sldm xla'.split())
SMALL_FILE = 1 << 20        # of a list of contents in an Office file
LIST_MAX = 16 << 20         # of a 7z's own list
BLOCKS_MAX = 20000          # of one RAR file
ENTRIES_MAX = 50000         # streams and folders of one older Office file
MARKS_MAX = 200000          # places in a 7z's list that may be the beginning of its names
LINES_MAX = 1000000         # before the sheets' names end, in an older Excel file
_PDF_LOCK = re.compile(rb'/Encrypt\s{0,20}(?:\d{1,10}\s{1,20}\d{1,5}\s{1,20}R|<<)')
_AES = b'\x24\x06\xf1\x07\x01'         # how a 7z names the way it is locked
_MACRO_FOLDERS = {'macros', 'vba', '_vba_project', '_vba_project_cur'}
_DECK_MACROS = re.compile(rb'\x02\x00\x00\x04\x0c\x00\x00\x00.{4}(?!\x00{4}).{4}', re.S)      # VBAInfoAtom, fHasMacros
_BROKEN = (*programs._BROKEN, StopIteration, IndexError, KeyError)

Found = namedtuple('Found', 'kind detail')


class Unchecked(Exception):
    """This file could not be checked: `memory` ran out, or its list has too many `marks`. It never counts as allowed."""


def text(kind):
    """The sentence for the person, or None for a kind that is not ours."""
    return PROGRAM_TEXT if kind == PROGRAM else MACRO_TEXT if kind == MACRO else LOCKED_TEXT if kind in LOCKED else None


class _Stream:
    """One stream of an OLE file, read where it is needed and never held as a whole: `sectors` names its pieces in the file."""

    def __init__(self, file, sectors, length, inner=None):
        self.file, self.sectors, self.length, self.inner = file, sectors, length, inner       # inner: the stream that holds the small ones
        self.size = 64 if inner else file.size

    def read(self, at, count):
        found, end = b'', min(at + count, self.length)
        while at < end:
            turn, skip = divmod(at, self.size)
            if turn >= len(self.sectors):
                break
            most = min(end - at, self.size - skip)
            number = self.sectors[turn]
            part = self.inner.read(number * 64 + skip, most) if self.inner else self.file._sector(number)[skip:skip + most]
            if not part:
                break
            found += part
            at += len(part)
        return found

    def holds(self, pattern, overlap=32):
        """Whether the pattern stands in it; a match is never longer than `overlap`."""
        last = b''
        for at in range(0, self.length, self.size):
            part = self.read(at, self.size)
            if not part:
                return False
            if pattern.search(last + part):
                return True
            last = (last + part)[-overlap:]
        return False


class Ole:
    """The directory and the streams of an OLE file ([MS-CFB]). Raises ValueError or struct.error for a broken one, and for one that names
    more than `ENTRIES_MAX` streams or more lines than `LINES_MAX`. It holds the file's tables, about a hundredth of its size, not its contents."""

    def __init__(self, data):
        self.data, shift = data, struct.unpack('<H', data[30:32])[0]
        if shift not in (9, 12):
            raise ValueError('sector size')
        self.size = 1 << shift
        folder, self.cutoff, small, more = (struct.unpack('<I', data[at:at + 4])[0] for at in (48, 56, 60, 68))
        room = len(data) // self.size + 1
        most = 2 * (room * 4 // self.size + 1) + 109        # twice what a table of every sector needs
        tables, steps = [n for n in struct.unpack('<109I', data[76:512]) if n < 0xFFFFFFFA], 0
        while more < 0xFFFFFFFA:
            block = struct.unpack(f'<{self.size // 4}I', self._sector(more))
            tables += [n for n in block[:-1] if n < 0xFFFFFFFA]
            more, steps = block[-1], steps + 1
            if len(tables) > most or steps > most:
                raise ValueError('a loop')
        self.table = self._numbers(tables)
        self.entries, self.names, count = [], set(), 0
        for number in self._chain(folder, self.table):
            raw = bytes(self._sector(number))
            for at in range(0, len(raw) - 127, 128):
                length, kind = struct.unpack('<HB', raw[at + 64:at + 67])
                if kind not in (1, 2, 5):
                    continue
                count += 1
                if count > ENTRIES_MAX:
                    raise ValueError('too many streams')
                name = raw[at:at + max(0, min(length, 64) - 2)].decode('utf-16-le', 'replace').lower()
                self.entries.append((name, kind, *struct.unpack('<II', raw[at + 116:at + 124])))
                if kind != 5:
                    self.names.add(name)
        self.inner = None
        short = self._chain(small, self.table)
        if len(short) > 2 * (len(data) // 16 // self.size + 1):     # twice what a table of every small piece needs
            raise ValueError('a table too long')
        self.small = self._numbers(short)

    def _numbers(self, sectors):
        found = array('I')
        for number in sectors:
            part = bytes(self._sector(number))
            found.frombytes(part[:len(part) // 4 * 4])
        if sys.byteorder == 'big':
            found.byteswap()
        return found

    def _sector(self, number):
        block = self.data[(number + 1) * self.size:(number + 2) * self.size]
        if not block:
            raise ValueError('beyond the end')
        return block

    @staticmethod
    def _chain(number, table):
        found = array('I')
        while number < 0xFFFFFFFA:
            if number >= len(table) or len(found) > len(table):
                raise ValueError('a broken chain')
            found.append(number)
            number = table[number]
        return found

    def stream(self, name):
        for found, kind, start, length in self.entries:
            if found != name or kind != 2:
                continue
            if length >= self.cutoff:
                return _Stream(self, self._chain(start, self.table), length)
            if not length:
                break
            if not self.inner:
                root = next(entry for entry in self.entries if entry[1] == 5)
                self.inner = _Stream(self, self._chain(root[2], self.table), len(self.data))
            return _Stream(self, self._chain(start, self.small), length, self.inner)
        return _Stream(self, (), 0)

    def book(self):
        """(has the macro sheets of the oldest Excel, is locked), from the lines that stand before the sheets' names end."""
        sheets = locked = False
        for name in ('workbook', 'book'):
            stream, at, lines = self.stream(name), 0, 0
            while len(head := stream.read(at, 10)) >= 4:
                kind, length = struct.unpack('<HH', head[:4])
                sheets |= kind == 0x85 and head[9:10] in (b'\1', b'\6')
                locked |= kind == 0x2F
                if kind == 0x0A or not (kind or length):
                    break
                at, lines = at + 4 + length, lines + 1
                if lines > LINES_MAX:
                    raise ValueError('too many lines')
        return sheets, locked

    def macros(self):
        return bool(self.names & _MACRO_FOLDERS) or self.stream('powerpoint document').holds(_DECK_MACROS)


def _older(data, refused):
    """An older Office file, or the shell Office puts around a newer one that it locks."""
    file = Ole(data)
    sheets, book = file.book()
    if OFFICE in refused:
        if 'encryptedpackage' in file.names or book:
            return Found(OFFICE, 'office')
        word = file.stream('worddocument').read(0, 12)
        if len(word) == 12 and word[:2] in (b'\xec\xa5', b'\xdc\xa5') and word[11] & 1:
            return Found(OFFICE, 'office')
        if file.stream('current user').read(12, 4) == b'\xdf\xc4\xd1\xf3':
            return Found(OFFICE, 'office')
    return Found(MACRO, 'macros') if MACRO in refused and (sheets or file.macros()) else None


class _Bytes:
    """Reads the numbers of a 7z's list one after the other."""

    def __init__(self, data):
        self.data, self.at = data, 0

    def take(self, count):
        if count < 0 or self.at + count > len(self.data):
            raise ValueError('beyond the end')
        self.at += count
        return self.data[self.at - count:self.at]

    def number(self):
        first, value = self.take(1)[0], 0
        for n in range(8):
            if not first & (0x80 >> n):
                return value | (first & (0x7F >> n)) << 8 * n
            value |= self.take(1)[0] << 8 * n
        return value

    def expect(self, *marks):
        if (mark := self.take(1)[0]) not in marks:
            raise ValueError('another form')
        return mark


def _packed_list(source, packed):
    """The list of a 7z that is packed itself, as 7-Zip writes it: one stream, one way of packing."""
    read = _Bytes(packed)
    read.expect(0x17)
    read.expect(6)
    place, streams = read.number(), read.number()
    read.expect(9)
    size = read.number()
    if read.expect(0, 10) == 10:
        read.expect(1)
        read.take(4)
        read.expect(0)
    for mark in (7, 11, 1, 0, 1):       # the ways of packing: one folder, stored here, with one coder
        read.expect(mark)
    flags = read.take(1)[0]
    coder, properties = read.take(flags & 15), read.take(read.number()) if flags & 32 else b''
    read.expect(12)
    length = read.number()
    if streams != 1 or flags & 0xD0 or not 0 < length <= LIST_MAX or size > LIST_MAX:
        raise ValueError('another form')
    source.seek(32 + place)
    data = source.read(size)
    if coder == b'\0':
        return data
    import lzma
    how = {'dict_size': max(4096, length)}          # more than the list itself it never looks back
    if coder == b'\3\1\1' and len(properties) == 5 and properties[0] < 225:
        first = properties[0]
        how.update(id=lzma.FILTER_LZMA1, lc=first % 9, lp=first // 9 % 5, pb=first // 45)
    elif coder == b'\x21':
        how.update(id=lzma.FILTER_LZMA2)
    else:
        raise ValueError('another form')
    try:
        return lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[how]).decompress(data, length)
    except lzma.LZMAError as error:
        raise ValueError('packed') from error


def _names_of_seven(data, room):
    """The names in a 7z's list. They are found by their form, not by reading everything that stands before them."""
    at, found, marks = data.find(b'\x11'), 0, 0
    while at >= 0:
        marks += 1
        if marks > MARKS_MAX:
            room.short = 'marks'
            return
        try:
            read = _Bytes(data)
            read.at = at + 1
            size, begin = read.number(), read.at
            if size >= 5 and size % 2 and data[begin:begin + 1] == b'\0' and data[begin + size - 2:begin + size] == b'\0\0':
                found += 1
                if found > 20:
                    room.unseen = True
                    return
                yield from data[begin + 1:begin + size].decode('utf-16-le', 'replace').split('\0')[:programs.ZIP_NAMES]
        except ValueError:
            pass
        at = data.find(b'\x11', at + 1)
    room.unseen |= not found


def _seven(source, refused, room):
    source.seek(12)
    place, size = struct.unpack('<QQ', source.read(16))
    if not 0 < size <= LIST_MAX:
        room.unseen |= size > 0
        return None
    source.seek(32 + place)
    data = source.read(size)
    for _ in range(3):
        if _AES in data:
            return Found(ARCHIVE, '7z') if ARCHIVE in refused else None
        if data[:1] != b'\x17':
            break
        data = _packed_list(source, data)
    return _named(_names_of_seven(data, room), refused) if data[:1] == b'\1' and PROGRAM in refused else None


def _named(names, refused):
    for name in names:
        if PROGRAM in refused and (kind := programs.by_name(name)) and not programs._only_an_address(name, kind, b''):
            return Found(PROGRAM, kind)
    return None


def _rar4(source, room):
    """(whether it is locked, the names) of each part of an older RAR file."""
    at = len(RAR4)
    for _ in range(BLOCKS_MAX):
        source.seek(at)
        head = source.read(7)
        if len(head) < 7:
            return
        kind, flags, size = struct.unpack('<2xBHH', head)
        rest = source.read(max(0, min(size, 1 << 16) - 7))
        if kind == 0x7B or size < 7:
            return
        more = struct.unpack('<I', rest[:4])[0] if flags & 0x8000 or kind in (0x74, 0x7A) else 0
        if kind == 0x73 and flags & 0x80:
            yield True, ''
            return
        if kind == 0x74:
            length, begin = struct.unpack('<H', rest[19:21])[0], 25
            if flags & 0x100:
                more, begin = more | struct.unpack('<I', rest[25:29])[0] << 32, 33
            yield bool(flags & 4), rest[begin:begin + length].partition(b'\0')[0].decode('utf-8', 'replace')
        at += size + more
    room.unseen = True


def _vint(data, at):
    value = 0
    for n in range(10):
        value |= (data[at + n] & 127) << 7 * n
        if data[at + n] < 128:
            return value, at + n + 1
    raise ValueError('number')


def _rar5(source, room):
    at = len(RAR5)
    for _ in range(BLOCKS_MAX):
        source.seek(at)
        size, begin = _vint(source.read(14) + bytes(10), 4)
        if not 0 < size <= 2 << 20:
            return
        source.seek(at + begin)
        head = source.read(size)
        if len(head) < size:
            return
        kind, place = _vint(head, 0)
        flags, place = _vint(head, place)
        extra, place = _vint(head, place) if flags & 1 else (0, place)
        more, place = _vint(head, place) if flags & 2 else (0, place)
        if kind == 4:
            yield True, ''
            return
        if kind == 5:
            return
        if kind == 2:
            how, place = _vint(head, place)
            for _ in range(2):
                _, place = _vint(head, place)
            place += 4 * bool(how & 2) + 4 * bool(how & 4)
            for _ in range(2):
                _, place = _vint(head, place)
            length, place = _vint(head, place)
            locked, record = False, max(place, size - extra)
            while record < size:
                long, next_one = _vint(head, record)
                locked |= _vint(head, next_one)[0] == 1
                record = next_one + long
                if not long:
                    break
            yield locked, head[place:place + length].decode('utf-8', 'replace')
        at += begin + size + more
    room.unseen = True


def _rar(blocks, refused):
    named = None
    for locked, name in blocks:
        if locked and ARCHIVE in refused:
            return Found(ARCHIVE, 'rar')
        named = named or _named([name], refused)
    return named


def _zip(source, refused, room, depth):
    if depth > programs.ZIP_DEPTH:
        room.unseen = True
        return None
    one, entries = programs._listed(source, room)
    room.names -= len(programs._once(entries))
    if ARCHIVE in refused and any(entry.flag_bits & 1 for entry in entries):
        return Found(ARCHIVE, 'zip')
    seen = set()
    for entry in entries:
        name = entry.filename.replace('\\', '/').lower()
        if MACRO in refused and (name.rpartition('/')[2].startswith('vbaproject') or '/macrosheets/' in name or name.endswith(tuple('.' + end for end in MACRO_ENDINGS))):
            return Found(MACRO, 'macros')
        place = entry.header_offset, entry.compress_type, entry.compress_size
        if entry.flag_bits & 1 or place in seen:
            continue
        seen.add(place)
        room.unseen |= room.bytes <= 0
        if room.bytes > 0:
            try:
                found = _entry(one, entry, name, refused, room, depth)
            except MemoryError:
                room.short = 'memory'
                continue
            except _BROKEN:
                continue
            if found:
                return found
    return None


def _entry(source, entry, name, refused, room, depth):
    contents = {'meta-inf/manifest.xml': (OFFICE, b'encryption-data', 'opendocument'), '[content_types].xml': (MACRO, b'macroEnabled', 'macros')}.get(name)
    file = programs._begins(source, entry, SMALL_FILE if contents else programs.HEAD)
    head = file.getvalue()
    if contents and contents[0] in refused and contents[1] in head:
        return Found(contents[0], contents[2])
    if not contents and len(head) == programs.HEAD and (head.startswith(_CONTAINERS) or (PDF in refused and b'%PDF-' in head[:1024])):
        most = min(room.one, max(programs.HEAD, room.bytes))
        file = programs._begins(source, entry, most)
        room.unseen |= file.seek(0, io.SEEK_END) >= most
    room.bytes -= file.seek(0, io.SEEK_END)
    return _inside(file, [entry.filename], refused, room, depth + 1)


def _whole(source):
    """All of an open file, held once: what is in memory is not copied, and a file on the disk is not read into it."""
    if hasattr(source, 'getbuffer'):
        return source.getbuffer()
    try:
        return mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ)
    except (AttributeError, OSError, ValueError):
        source.seek(0)
        return memoryview(source.read())


def _inside(source, names, refused, room, depth=1):
    source.seek(0)
    head = source.read(programs.HEAD)
    if OTHER in refused and (head.lstrip(b'\xef\xbb\xbf \t\r\n').startswith(_SEALED) or any(programs._end_of(name)[0] in SEALED_ENDINGS for name in names)):
        return Found(OTHER, 'sealed')
    if head.startswith(OLE):
        with _whole(source) as data:
            return _older(data, refused)
    if PDF in refused and b'%PDF-' in head[:1024]:
        with _whole(source) as data:
            return Found(PDF, 'pdf') if _PDF_LOCK.search(data) else None
    if head.startswith(SEVEN):
        return _seven(source, refused, room)
    if head.startswith((RAR4, RAR5)):
        return _rar((_rar4 if head.startswith(RAR4) else _rar5)(source, room), refused)
    return _zip(source, refused, room, depth)


def look(source, names, refused=DEFAULT, room=None, more=()):
    """`Found(kind, detail)` for the first thing in this open file that the table refuses, or None. `names`: every name the file goes by;
    `more`: endings an administrator added to the programs. `room.unseen` says afterwards whether a limit was reached.
    `Unchecked` when nothing was found and a part of it could not be checked."""
    names, room = [str(name) for name in names], room or programs.Room()
    again = programs.Room(room.names, room.bytes, room.one)         # the second look unfolds the same zips once more
    room.short = ''
    try:
        found = _look(source, names, refused, room, again, more)
    except MemoryError:
        found, room.short = None, 'memory'
    finally:
        room.unseen |= again.unseen
    if not found and (short := room.short or again.short):
        raise Unchecked(short)
    return found


def _look(source, names, refused, room, again, more):
    if PROGRAM in refused:
        if kind := programs.program(source, names, room):
            return Found(PROGRAM, kind)
        if end := next((end for name in names if (end := programs._end_of(name)[0]) and end in more), None):
            return Found(PROGRAM, end)
    if MACRO in refused and any(programs._end_of(name)[0] in MACRO_ENDINGS for name in names):
        return Found(MACRO, 'macros')
    if not set(refused) - {PROGRAM}:
        # Left to look at are the names in a 7z or a RAR, also in one that stands in a zip; an older Office file has none.
        source.seek(0)
        if source.read(8).startswith(OLE):
            return None
    try:
        return _inside(source, names, refused, again)
    except _BROKEN:
        return None
