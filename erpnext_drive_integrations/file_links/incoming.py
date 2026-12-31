"""A file that comes in from a stranger (P397): its name, its kind and the virus scan. Without Frappe.

`check` says whether the file may be kept. Everything it cannot be sure of is a refusal: a program by its name or its
first bytes, one inside a zip, macros, a zip it cannot read or the scanner would not read whole, a virus, and a file
the scanner could not be asked about. The
scanner is the shared one (P273); the ERP hands it the bytes over the scanner network, as the documents app does
(`integrations/dms/virus_scan.py`, which runs inside another image and so has its own copy; a test keeps the two
reading the scanner's answers alike).
"""
import hashlib
import io
import mmap
import os
import re
import socket
import struct
import threading
import time
import unicodedata
import zipfile
import zlib
from collections import namedtuple

SCANNER_HOST = os.environ.get('CLOUD_SCANNER_HOST', 'clamav')
SCANNER_PORT = int(os.environ.get('CLOUD_SCANNER_PORT', '3310'))
SCAN_SECONDS = 45          # the scanner answers after about 28 s while it reloads its signatures
CHUNK = 1 << 16
NAME_MAX = 150
# What the scanner reads (integrations/scanner/start.sh): one file up to CI_SCANNER_CLAMAV_MAX_SCAN_MB, and of one upload
# four times that with everything unpacked. Above it says "OK" for what it did not read, so what holds more is refused
# here, with room for what the scanner counts besides.
SCANNER_MAX_MB = int(os.environ.get('CLOUD_SCANNER_MAX_MB', '100'))
ENTRY_MAX = SCANNER_MAX_MB << 20
UNPACKED_MAX = 3 * ENTRY_MAX
ZIP_NAMES_MAX = 5000        # the scanner stops at 10000
ZIP_LIST_MAX = 4 << 20      # bytes of a zip's list of names
ZIP_DEPTH = 3               # an office file is a zip itself, and may hold another
CLEAN, INFECTED, NOT_SCANNED = 'clean', 'infected', 'not_scanned'

# Programs and scripts of Windows, macOS, Linux and Android; web pages (fake sign-ins); Office files with macros; disk
# images and archives whose names cannot be read here. A zip is taken: its names are read.
REFUSED_KINDS = tuple(sorted(set('''
 exe com scr pif msi msix msixbundle appx appxbundle msp mst dll sys drv cpl ocx bat cmd ps1 psm1 psd1 ps1xml vbs vbe
 js jse mjs ws wsf wsh wsc hta jar jnlp reg inf scf lnk url website desktop chm hlp gadget application appref-ms msc
 settingcontent-ms library-ms search-ms searchconnector-ms xll wll xla xlam ppam docm dotm xlsm xltm xlsb pptm potm
 ppsm sldm app command pkg dmg workflow scpt sh bash zsh csh ksh run bin deb rpm appimage flatpak flatpakref snap elf
 so py pyw pyz pl rb php apk apks xapk aab ipa iso img vhd vhdx vmdk wim cab ace arj lzh 7z rar tar gz tgz bz2 tbz xz
 txz zst html htm xhtml xht shtml mht mhtml svg svgz one onepkg rdp iqy slk mdb accdb appinstaller diagcab pyc
 sct'''.split())))
# Of these, the programs and scripts: what runs code when it is opened on Windows, macOS, Linux or Android, and the starters
# that begin a program. `program` below is the only one that reads it: an arriving mail with one is refused (P17). Not here: macros,
# archives, disk images (iso, dmg), web pages, pictures, databases, `.bin` (it says nothing; the first bytes do), and what
# opens a page or a folder and runs nothing (website, library-ms, rdp). A `.url` counts by where it leads.
PROGRAM_KINDS = tuple(sorted(set('''
 exe com scr pif msi msix msixbundle appx appxbundle appinstaller msp mst dll sys drv cpl ocx xll wll bat cmd ps1 psm1 psd1
 ps1xml vbs vbe js jse mjs ws wsf wsh wsc sct hta jar jnlp reg inf scf lnk desktop chm hlp gadget application appref-ms msc
 settingcontent-ms diagcab app command pkg workflow scpt sh bash zsh csh ksh run deb rpm appimage flatpak flatpakref snap elf
 so py pyw pyz pyc pl rb php apk apks xapk aab ipa'''.split())))
_STARTS = (b'MZ', b'\x7fELF', b'#!', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf',
           b'\xce\xfa\xed\xfe', b'\xcf\xfa\xed\xfe', b'L\x00\x00\x00\x01\x14\x02\x00', b'Rar!\x1a\x07',
           b"7z\xbc\xaf'\x1c", b'MSCF', b'dex\n')
_WINDOWS_NAMES = re.compile(r'(con|prn|aux|nul|com[0-9]|lpt[0-9])\s*(\.|$)', re.I)

Checked = namedtuple('Checked', 'problem detail sha256 size')


def clean_name(name):
    """One safe file name: no folders, no invisible or direction-changing characters, not a reserved name, at most
    150 characters with its ending kept; never empty."""
    name = unicodedata.normalize('NFC', str(name or ''))
    name = re.split(r'[\\/]', name)[-1]
    name = ''.join(' ' if c.isspace() else c for c in name if c.isspace() or unicodedata.category(c)[0] != 'C')
    name = re.sub(r'\s+', ' ', re.sub(r'[<>:"|?*]', '-', name)).strip(' .')
    stem, dot, end = name.rpartition('.')
    if dot and len(end) <= 20:
        name = stem[:NAME_MAX - 1 - len(end)].rstrip(' .') + '.' + end
    else:
        name = name[:NAME_MAX].rstrip(' .')
    if _WINDOWS_NAMES.match(name):
        name = '_' + name[:NAME_MAX - 1]
    return name if name.strip(' .-_') else 'file'


def refused_name(name):
    """The ending that makes a (cleaned) name one we do not take, or None."""
    _, dot, end = name.rpartition('.')
    end = end.strip().lower()
    return end if dot and end in REFUSED_KINDS else None


OLE = bytes.fromhex('d0cf11e0a1b11ae1')      # the older Office files, and what Office locks with a password
_MACRO_FOLDERS = {'macros', 'vba', '_vba_project', '_vba_project_cur'}
_DECK_MACROS = re.compile(rb'\x02\x00\x00\x04\x0c\x00\x00\x00.{4}(?!\x00{4}).{4}', re.S)      # VBAInfoAtom, fHasMacros


class _Ole:
    """The directory and the streams of an OLE file ([MS-CFB]). Raises ValueError or struct.error for a broken one."""

    def __init__(self, data):
        self.data, shift = data, struct.unpack('<H', data[30:32])[0]
        if shift not in (9, 12):
            raise ValueError('sector size')
        self.size = 1 << shift
        folder, self.cutoff, small, more = (struct.unpack('<I', data[at:at + 4])[0] for at in (48, 56, 60, 68))
        tables, room = list(struct.unpack('<109I', data[76:512])), len(data) // self.size + 1
        while more < 0xFFFFFFFA:
            block = struct.unpack(f'<{self.size // 4}I', self._sector(more))
            tables, more = tables + list(block[:-1]), block[-1]
            if len(tables) > room + 2 * self.size:
                raise ValueError('a loop')
        self.table = self._numbers(b''.join(self._sector(n) for n in tables if n < 0xFFFFFFFA))
        raw = b''.join(map(self._sector, self._chain(folder, self.table)))
        self.entries = []
        for at in range(0, len(raw) - 127, 128):
            length, kind = struct.unpack('<HB', raw[at + 64:at + 67])
            if kind in (1, 2, 5):
                name = raw[at:at + max(0, min(length, 64) - 2)].decode('utf-16-le', 'replace').lower()
                self.entries.append((name, kind, *struct.unpack('<II', raw[at + 116:at + 124])))
        self.names = {name for name, kind, *_ in self.entries if kind != 5}
        self.small = self._numbers(b''.join(map(self._sector, self._chain(small, self.table))))

    @staticmethod
    def _numbers(raw):
        return struct.unpack(f'<{len(raw) // 4}I', raw[:len(raw) // 4 * 4])

    def _sector(self, number):
        block = self.data[(number + 1) * self.size:(number + 2) * self.size]
        if not block:
            raise ValueError('beyond the end')
        return block

    @staticmethod
    def _chain(number, table):
        found = []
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
                return b''.join(map(self._sector, self._chain(start, self.table)))[:length]
            root = next(entry for entry in self.entries if entry[1] == 5)
            whole = b''.join(map(self._sector, self._chain(root[2], self.table))) if length else b''
            return b''.join(whole[n * 64:n * 64 + 64] for n in (self._chain(start, self.small) if length else ()))[:length]
        return b''


def _ole_problem(data):
    """An older Office file: macros (Word and Excel keep them in folders of their own names, PowerPoint in its stream),
    the still older macro sheets of Excel, and a password."""
    try:
        file = _Ole(data)
        if file.names & _MACRO_FOLDERS or _DECK_MACROS.search(file.stream('powerpoint document')):
            return 'refused_kind', 'macros'
        if 'encryptedpackage' in file.names:
            return 'locked_archive', 'password'
        for book in ('workbook', 'book'):
            stream, at = file.stream(book), 0
            while at + 4 <= len(stream):
                kind, length = struct.unpack('<HH', stream[at:at + 4])
                if kind == 0x85 and stream[at + 9:at + 10] in (b'\1', b'\6'):
                    return 'refused_kind', 'macros'
                if kind == 0x2F:
                    return 'locked_archive', 'password'
                if kind == 0x0A or not (kind or length):        # the sheets' names come before the first end
                    break
                at += 4 + length
    except (ValueError, struct.error, StopIteration):
        return 'locked_archive', 'damaged'
    return None, ''


class _Refused(Exception):
    pass


class _Room:
    """How many names and bytes one upload may still unfold to."""

    def __init__(self, size):
        self.names, self.bytes = ZIP_NAMES_MAX, UNPACKED_MAX - size


def _unpacked(source, archive, entry):
    """One file of a zip in pieces, exactly as long as the zip's list says: the list is the sender's word, and a program
    that unpacks it may believe the packed bytes instead."""
    if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise _Refused('packing')
    archive.open(entry).close()     # raises when the file's own head names another file
    source.seek(entry.header_offset + 26)
    source.seek(sum(struct.unpack('<HH', source.read(4))), 1)
    left, size = entry.compress_size, 0
    unzip = zlib.decompressobj(-15) if entry.compress_type == zipfile.ZIP_DEFLATED and left else None
    while left > 0:
        packed = source.read(min(left, CHUNK))
        if not packed:
            raise _Refused('damaged')
        left -= len(packed)
        while True:
            block = unzip.decompress(packed, 1 << 20) if unzip else packed
            packed = unzip.unconsumed_tail if unzip else b''
            size += len(block)
            if size > entry.file_size:
                raise _Refused('damaged')
            yield block
            if not packed and len(block) < 1 << 20:
                break
    if size != entry.file_size or (unzip and (not unzip.eof or unzip.unused_data)):
        raise _Refused('damaged')


def _zip_problem(source, room, depth=1):
    # What the end of the zip says about its list, before Python reads all of it into memory.
    end = zipfile._EndRecData(source)
    if not end or depth > ZIP_DEPTH:
        return 'locked_archive', 'damaged' if depth <= ZIP_DEPTH else 'zip in a zip'
    if end[zipfile._ECD_ENTRIES_TOTAL] > room.names or end[zipfile._ECD_SIZE] > ZIP_LIST_MAX:
        return 'locked_archive', 'too many files'
    with zipfile.ZipFile(source) as archive:
        entries = archive.infolist()
        room.names -= len(entries)
        if room.names < 0:
            return 'locked_archive', 'too many files'
        for entry in entries:
            if entry.flag_bits & 0x1:
                return 'locked_archive', 'password'
            inner = clean_name(entry.filename).lower()
            if 'macrosheets/' in entry.filename.lower():
                return 'refused_kind', 'macros'
            # Office files are zips: printer settings and embedded objects are .bin; vbaProject.bin is a macro.
            if not (entry.is_dir() or (inner.endswith('.bin') and not inner.startswith('vbaproject'))):
                if refused_name(inner):
                    return 'refused_kind', 'in the zip: ' + refused_name(inner)
                if inner.endswith('.zip'):      # it would hide its names from this check
                    return 'locked_archive', 'zip in a zip'
            room.bytes -= entry.file_size
            if entry.file_size > ENTRY_MAX or room.bytes < 0:
                return 'locked_archive', 'too large unpacked'
            start, whole = b'', None
            for block in _unpacked(source, archive, entry):
                if len(start) < 16:
                    start += block[:16]
                    whole = bytearray() if start.startswith((OLE, b'PK\x03\x04')) else None
                    if start.startswith(_STARTS):
                        return 'refused_kind', 'in the zip: first bytes'
                if whole is not None:
                    whole += block
            if whole is not None:
                found = _ole_problem(bytes(whole)) if start.startswith(OLE) else _zip_problem(io.BytesIO(whole), room, depth + 1)
                if found[0]:
                    return found
    return None, ''


def content_problem(path):
    """(`refused_kind` or `locked_archive`, detail) for what the bytes say, or (None, ''). The name plays no part."""
    with open(path, 'rb') as stream:
        start = stream.read(16)
        if start.startswith(_STARTS):
            return 'refused_kind', 'first bytes'
        if start.startswith(OLE):
            with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
                return _ole_problem(data)
        if not zipfile.is_zipfile(path):
            return ('locked_archive', 'damaged') if start.startswith((b'PK\x03\x04', b'PK\x05\x06')) else (None, '')
        try:
            return _zip_problem(stream, _Room(os.path.getsize(path)))
        except _Refused as why:
            return 'locked_archive', str(why)
        except (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, ValueError, OSError, EOFError, struct.error):
            return 'locked_archive', 'damaged'


_CODE = (b'\x7fELF', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf', b'\xce\xfa\xed\xfe', b'\xcf\xfa\xed\xfe',
         b'L\x00\x00\x00\x01\x14\x02\x00', b'dex\n', b'!<arch>\ndebian', b'\xed\xab\xee\xdb', b'xar!')
_INSTALLER = bytes.fromhex('84100c0000000000c000000000000046')       # the class an .msi has in its first directory entry
_LEADS_TO = re.compile(rb'(?im)^[ \t]*url[ \t]*=[ \t]*(\S*)')
_BROKEN = (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, ValueError, OSError, EOFError, struct.error, _Refused)
HEAD = 4096
URL_MAX = 1 << 20
NAMES_OF_ONE = 50           # a name can be read in a few ways; nobody gives one file more
_WORDS_TOO = ('com', 'pl', 'run')         # also the end of a web address or a sentence: "Site list www.example.com"


def _program_bytes(head):
    """Whether these first bytes are a program's, whatever its name. A text that begins with "MZ" or "#!" is a text."""
    return head.startswith(_CODE) or (head.startswith(b'MZ') and b'\0' in head[:64])


def _installer(stream):
    """Whether an open OLE file is a Windows installer (.msi) under another name."""
    stream.seek(0)
    head = stream.read(52)
    if len(head) < 52 or head[30] not in (9, 12):
        return False
    stream.seek((struct.unpack('<I', head[48:52])[0] + 1 << head[30]) + 80)
    return stream.read(16) == _INSTALLER


def _program_name(name):
    _, dot, end = clean_name(name).rpartition('.')
    end = end.strip().lower()
    if not dot or end not in PROGRAM_KINDS or (end in _WORDS_TOO and (' ' in clean_name(name) or 'www.' in name.lower())):
        return None
    return end


def _is_url(name):
    return clean_name(name).lower().endswith('.url')


def _starter(data):
    """Whether a `.url` leads to anything but a web page: it can start a program. An ordinary one has a few lines, in one or two bytes a letter."""
    lines = data.replace(b'\0', b'').replace(b'\r', b'\n').lstrip(b'\xef\xbb\xbf\xff\xfe')
    return len(data) >= URL_MAX or any(not to.lower().startswith((b'http://', b'https://')) for to in _LEADS_TO.findall(lines))


def _zip_end(source):
    """(the zip, what its end says) also when so much was added after it that Python looks for the end in vain; (source, None) for no zip."""
    end = zipfile._EndRecData(source)
    if end:
        return source, end
    source.seek(0)
    data = source.read(ENTRY_MAX + 1)
    at = len(data)
    for _ in range(50 if data.startswith(b'PK\x03\x04') else 0):
        at = data.rfind(b'PK\x05\x06', 0, at)
        if at < 0:
            break
        try:
            cut = io.BytesIO(data[:at + 22 + struct.unpack('<H', data[at + 20:at + 22])[0]])
            end = zipfile._EndRecData(cut)
            if end and zipfile.ZipFile(cut).infolist():
                return cut, end
        except _BROKEN:
            pass
    return source, None


def _program_in_zip(source, room, depth=1):
    """All names come first, also the ones of locked files: neither a password nor another problem before it hides a program. Of
    each file only the beginning is unpacked, and of a zip or an older Office file all of it, within the limits of `check`."""
    source, end = _zip_end(source)
    if not end or depth > ZIP_DEPTH or end[zipfile._ECD_ENTRIES_TOTAL] > room.names or end[zipfile._ECD_SIZE] > ZIP_LIST_MAX:
        return None
    with zipfile.ZipFile(source) as archive:
        entries = [entry for entry in archive.infolist() if not entry.is_dir()]
        room.names -= len(entries)
        if room.names < 0:
            return None
        document = bool(entries) and entries[0].filename == 'mimetype'
        for entry in entries:
            kind = _program_name(entry.filename)
            # LibreOffice keeps the scripts of a document in this folder: they are its macros.
            if kind and not (document and kind in ('py', 'js') and entry.filename.startswith('Scripts/')):
                return kind
        for entry in entries:
            if entry.flag_bits & 0x1:
                continue
            if found := _program_entry(source, archive, entry, room, depth):
                return found
    return None


def _program_entry(source, archive, entry, room, depth):
    data, url = bytearray(), _is_url(entry.filename)
    try:
        for block in _unpacked(source, archive, entry):
            data += block
            room.bytes -= len(block)
            if room.bytes < 0 or len(data) > ENTRY_MAX or (
                    len(data) >= (URL_MAX if url else HEAD) and not data.startswith((OLE, b'PK\x03\x04'))):
                break
    except _BROKEN:
        pass            # what was read of it counts, and the next file may be readable
    head = bytes(data[:HEAD])
    if _program_bytes(head):
        return 'content'
    if url and _starter(bytes(data)):
        return 'url'
    if head.startswith(OLE):
        return 'msi' if _installer(io.BytesIO(data)) else None
    try:
        return _program_in_zip(io.BytesIO(data), room, depth + 1) if head.startswith(b'PK\x03\x04') else None
    except _BROKEN:
        return None


def program(path, *names):
    """What makes this file a program or a zip with one: an ending of `PROGRAM_KINDS`, `url`, `names` for too many of them, or `content` for the first bytes; None
    for every other file, also one `check` refuses for macros, a password or its size. `names`: every name the file goes by."""
    if len(names) > NAMES_OF_ONE:
        return 'names'
    for name in names:
        if _program_name(name):
            return _program_name(name)
    with open(path, 'rb') as stream:
        head = stream.read(HEAD)
        if _program_bytes(head):
            return 'content'
        if any(map(_is_url, names)) and _starter(head + stream.read(URL_MAX)):
            return 'url'
        try:
            if head.startswith(OLE):
                return 'msi' if _installer(stream) else None
            return _program_in_zip(stream, _Room(0)) if head.startswith(b'PK\x03\x04') or zipfile.is_zipfile(path) else None
        except _BROKEN:
            return None


def answers(timeout=5):
    """Whether the scanner's daemon is there (`PING`), so that a dead one is not asked once for each waiting file."""
    try:
        with socket.create_connection((SCANNER_HOST, SCANNER_PORT), timeout=timeout) as conn:
            conn.sendall(b'zPING\0')
            return conn.recv(16).startswith(b'PONG')
    except OSError:
        return False


RUN_SECONDS = 60


class Run:
    """One run of the minute's job: the scanner is asked once whether it is there, and one that answers no more, or a
    hanging one, holds the run for `RUN_SECONDS` and one scan at most. What is not asked is `not_scanned` and waits."""

    def __init__(self):
        self.end, self.failed, self._there = time.monotonic() + RUN_SECONDS, 0, None

    @property
    def there(self):
        if self._there is None:
            self._there = answers()
        return self._there

    def may_scan(self):
        return self.failed < 3 and time.monotonic() < self.end and self.there


def scan(path, host=None, port=None, timeout=SCAN_SECONDS):
    """(`clean`, ''), (`infected`, the virus's name), (`locked_archive`, the limit) or (`not_scanned`, why). Never raises for the scanner."""
    with open(path, 'rb') as stream:
        return scan_stream(stream, host, port, timeout)


def scan_stream(stream, host=None, port=None, timeout=SCAN_SECONDS):
    """The same for an open file, read from where it stands to its end."""
    reply = b''
    try:
        with socket.create_connection((host or SCANNER_HOST, port or SCANNER_PORT), timeout=timeout) as conn:
            try:
                conn.sendall(b'zINSTREAM\0')
                while True:
                    block = stream.read(CHUNK)
                    conn.sendall(struct.pack('!L', len(block)) + block)
                    if not block:
                        break
            except OSError:
                pass        # above its limit the scanner stops reading; its answer says so
            while not reply.endswith(b'\0'):
                got = conn.recv(4096)
                if not got:
                    break
                reply += got
    except OSError as error:
        if not reply:
            return NOT_SCANNED, type(error).__name__
    return read_answer(reply)


SCANNING = threading.BoundedSemaphore(2)
SCAN_WAIT = 20


def in_turn(look):
    """`look` scans a file our own people send, in chat or in a mail: two at once in one server process, together, so a scanner
    that hangs does not hold every request. One that waited 20 seconds in vain is `not_scanned`, and the app may ask again."""
    if not SCANNING.acquire(timeout=SCAN_WAIT):
        return NOT_SCANNED, 'busy'
    try:
        return look()
    finally:
        SCANNING.release()


def read_answer(reply):
    text = reply.rstrip(b'\0').decode('utf-8', 'replace').strip()
    if text.endswith(' FOUND'):
        name = text[:-len(' FOUND')].split(':', 1)[-1].strip()[:120] or 'unknown'
        # With `AlertExceedsMax` the scanner says so of a file it did not read whole: no virus, and not clean.
        return ('locked_archive' if name.startswith('Heuristics.Limits.Exceeded') else INFECTED), name
    if text.endswith(': OK'):
        return CLEAN, ''
    if 'size limit exceeded' in text:       # an answer about this file, and the same one every time
        return 'locked_archive', text[:120]
    return NOT_SCANNED, text[:120] or 'no answer'


def fingerprint(path):
    """The file's SHA-256 (hex) and size."""
    digest, size = hashlib.sha256(), 0
    with open(path, 'rb') as stream:
        while True:
            block = stream.read(CHUNK)
            if not block:
                return digest.hexdigest(), size
            digest.update(block)
            size += len(block)


def check(path, name, run=None):
    """Whether a file under this (cleaned) name may be kept: `problem` is None, `refused_kind`, `locked_archive`,
    `infected` or `not_scanned`; `detail` is for the record, never for a stranger. A refused kind is not scanned."""
    sha256, size = fingerprint(path)
    kind = refused_name(name)
    problem, detail = ('refused_kind', kind) if kind else content_problem(path)
    if not problem and run and not run.may_scan():
        problem, detail = NOT_SCANNED, 'not asked'
    elif not problem:
        said, detail = scan(path)
        if run and said == NOT_SCANNED:
            run.failed += 1
        problem = None if said == CLEAN else said
    return Checked(problem, detail, sha256, size)
