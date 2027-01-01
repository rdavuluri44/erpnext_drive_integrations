"""Whether a file is a program or script, or a zip with one (P17). Standard library only.

This file stands twice, word for word: here for the ERP and in `integrations/mail/filter/` for the mail server's filter, which runs
without the ERP. `tests/test_programs.py` keeps the two equal.

Every name and byte is a stranger's. So each pattern reads a text once from left to right and never more than `NAME_READ` or `URL_MAX` of it,
and a `Room` says how many names and bytes one mail may unfold to.
"""
import io
import re
import struct
import unicodedata
import urllib.parse
import zipfile
import zlib
from collections import namedtuple

# What runs code when it is opened on Windows, macOS, Linux or Android, and the starters that begin a program. A part of
# `incoming.REFUSED_KINDS`. Not here: macros, archives, disk images (iso, dmg), web pages, pictures, databases, `.bin` (it says nothing; the first
# bytes do), and what opens a page or a folder and runs nothing (website, library-ms, rdp). A `.url` counts by where it leads.
KINDS = tuple(sorted(set('''
 exe com scr pif msi msix msixbundle appx appxbundle appinstaller msp mst dll sys drv cpl ocx xll wll bat cmd ps1 psm1 psd1
 ps1xml vbs vbe js jse mjs ws wsf wsh wsc sct hta jar jnlp reg inf scf lnk desktop chm hlp gadget application appref-ms msc
 settingcontent-ms diagcab app command pkg workflow scpt sh bash zsh csh ksh run deb rpm appimage flatpak flatpakref snap elf
 so py pyw pyz pyc pl rb php apk apks xapk aab ipa'''.split())))
WORDS_TOO = ('com', 'pl', 'run')        # also the end of a web address or a sentence: "Site list www.example.com"
NAMES_OF_ONE = 50           # a name can be read in a few ways; nobody gives one file more
NAME_READ = 300             # an ending stands in the last letters of a name
HEAD = 4096
URL_MAX = 1 << 20
ZIP_NAMES = 5000            # of one zip
ZIP_LIST = 4 << 20          # bytes of its list of names
ZIP_DEPTH = 3               # an Office file is a zip itself, and may hold another
END_MARKS, LISTS_READ = 1000, 3         # after a zip's end somebody may write false ones; looking at a mark costs nothing, reading a list does
OLE = bytes.fromhex('d0cf11e0a1b11ae1')
ZIP, LISTED = b'PK\x03\x04', b'PK\x01\x02'         # what begins a file in a zip, and its line in the zip's list
_SHOWN = (b'%PDF-', b'\x89PNG\r\n', b'\xff\xd8\xff', b'GIF8', b'II*\0', b'MM\0*')       # a PDF or a picture
_OF_A_MAC = b'\0\x05\x16\7'        # what a Mac keeps beside a file, as "._" and the file's name
_CODE = (b'\x7fELF', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf', b'\xce\xfa\xed\xfe', b'\xcf\xfa\xed\xfe',
         b'L\x00\x00\x00\x01\x14\x02\x00', b'dex\n', b'!<arch>\ndebian', b'\xed\xab\xee\xdb', b'xar!')
_INSTALLER = bytes.fromhex('84100c0000000000c000000000000046')       # the class an .msi has in its first directory entry
_LEADS_TO = re.compile(rb'(?im)^[ \t]*url[ \t]*=[ \t]*(\S*)')
_BROKEN = (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, ValueError, OSError, EOFError, struct.error, OverflowError)


Listed = namedtuple('Listed', 'filename flag_bits compress_type compress_size header_offset')      # as `zipfile.ZipInfo` has them


class Room:
    """How many names and bytes the zips of one mail may unfold to, and how much of one file inside a zip is held at a time.
    `unseen`: a limit was reached, and something was not looked at. `short`: why a file could not be checked at all, `memory` or `marks`."""

    def __init__(self, names=20000, size=64 << 20, one=16 << 20):
        self.names, self.bytes, self.one, self.unseen, self.short = names, size, one, False, ''


def _end_of(name):
    """(the ending, the letters before it) of a name's last letters, without its folder and what nobody sees and Windows leaves out."""
    tail = re.split(r'[\\/]', name[-NAME_READ:])[-1]
    if not tail.isprintable():      # else none of them is there
        tail = ''.join(' ' if one.isspace() else one for one in tail if one.isspace() or unicodedata.category(one)[0] != 'C')
    before, dot, end = tail.strip(' .<>:"|?*').rpartition('.')
    return (end.strip().lower() if dot else ''), before.strip()


def by_name(name):
    """The ending that makes this name a program's, or None. The name counts as it is written and with its %20 as spaces."""
    for one in dict.fromkeys((name[-NAME_READ:], urllib.parse.unquote(name[-NAME_READ:]))):
        end = _end_of(one)[0]
        if end in KINDS:
            return end
    return None


def by_bytes(head):
    """Whether these first bytes are a program's, whatever its name. A text that begins with "MZ" or "#!" is a text."""
    return head.startswith(_CODE) or (head.startswith(b'MZ') and b'\0' in head[:64])


def _only_an_address(name, end, head):
    """Whether "order-firm.com" is no program: a PDF or a picture by its first bytes; or a name with a space, "www." or an "@", and nothing at
    the beginning of the file that runs."""
    if end not in WORDS_TOO or by_bytes(head) or head.startswith(b'#!'):
        return False
    if head.startswith(_OF_A_MAC) and re.split(r'[\\/]', name[-NAME_READ:])[-1].startswith('._'):
        return True
    spoken = _end_of(urllib.parse.unquote(name[-NAME_READ:]))[1].lower()
    return head.startswith(_SHOWN) or (head[:4] == b'RIFF' and head[8:12] == b'WEBP') or any(one in spoken for one in (' ', 'www.', '@'))


def _installer(source):
    """Whether an open OLE file is a Windows installer (.msi) under another name."""
    source.seek(0)
    head = source.read(52)
    if len(head) < 52 or head[30] not in (9, 12):
        return False
    source.seek((struct.unpack('<I', head[48:52])[0] + 1 << head[30]) + 80)
    return source.read(16) == _INSTALLER


def _starter(data):
    """Whether a `.url` leads to anything but a web page: it can start a program. An ordinary one has a few lines, in one or two bytes a letter."""
    lines = data[:URL_MAX].replace(b'\0', b'').replace(b'\r', b'\n').lstrip(b'\xef\xbb\xbf\xff\xfe')
    return len(data) >= URL_MAX or any(not to.group(1)[:8].lower().startswith((b'http://', b'https://')) for to in _LEADS_TO.finditer(lines))


def _may(end, room):
    return end[zipfile._ECD_ENTRIES_TOTAL] <= min(ZIP_NAMES, room.names) and end[zipfile._ECD_SIZE] <= ZIP_LIST


def _zips(source, room):
    """The zip in this file, its list not longer than the limits. When much was added after its end, Python finds none; the last end marks
    are then tried, and of each its own words are read before its list is."""
    try:
        end = zipfile._EndRecData(source)
    except _BROKEN:
        end = None
    if end:
        if _may(end, room):
            yield source
        return
    source.seek(0)
    if source.read(4) != ZIP:
        return
    source.seek(0)
    data = source.read()
    at, lists = len(data), 0
    for _ in range(END_MARKS):
        at = data.rfind(b'PK\x05\x06', 0, at)
        if at < 0 or lists == LISTS_READ:
            return
        if at + 22 > len(data):
            continue
        names, size, start, more = struct.unpack('<HIIH', data[at + 10:at + 22])
        if names <= min(ZIP_NAMES, room.names) and size <= ZIP_LIST and start + size <= at and data[at - size:at - size + 4] == LISTED:
            lists += 1
            yield io.BytesIO(data[:at + 22 + more])


def _records(source, room):
    """The files of a zip whose list Python does not read, or whose list and end do not fit together: straight from the list's own lines, and
    from what stands before each file, because a line may be false or missing. Other programs open such a zip."""
    source.seek(0)
    data, most = source.read(), max(0, min(ZIP_NAMES, room.names))
    for mark, length in ((LISTED, 46), (ZIP, 30)):
        at, seen = data.find(mark), 0
        while 0 <= at <= len(data) - length and seen < most:
            if mark == LISTED:
                flags, how, size, name, more, begin = struct.unpack('<8xHH8xI4xHH10xI', data[at:at + 46])
            else:
                flags, how, size, name, more = struct.unpack('<6xHH8xI4xHH', data[at:at + 30])
                begin, size = at, size or len(data)         # it may stand behind the file instead
            where = at + length + name
            seen += 1
            called = [data[max(at + length, where - 4 * NAME_READ):where]]
            if b'\0' in called[0]:
                called.append(called[0].partition(b'\0')[0])
            extra = data[where:where + min(more, HEAD)]
            if (other := extra.find(b'up')) >= 0:       # the name once more, in Unicode
                called.append(extra[other + 9:other + 4 + int.from_bytes(extra[other + 2:other + 4], 'little')])
            for one in called:
                if one and one[-1:] != b'/':
                    yield Listed(one.decode('utf-8' if flags & 0x800 or one is not called[0] else 'cp437', 'replace'), flags, how, size, begin)
            at = data.find(mark, at + 4)
        room.unseen |= seen == most and at >= 0


def _at(source, place):
    source.seek(place)
    return source.read(4)


def _named_alike(source, files):
    """Whether every line of the list says the name that stands before its file too."""
    for one in files:
        source.seek(max(0, one.header_offset))      # a made-up place may lie before the file
        head = source.read(30)
        if len(head) < 30 or head[:4] != ZIP or one.header_offset < 0:
            return False
        flags, length = struct.unpack('<6xH18xH', head[:28])
        if source.read(length).decode('utf-8' if flags & 0x800 else 'cp437', 'replace') != one.orig_filename:
            return False
    return True


def _once(entries):
    """Each name at each place once: Python, a line of the list and what stands before the file mostly say the same."""
    return list({(entry.filename[-NAME_READ:], entry.header_offset): entry for entry in reversed(entries)}.values())[::-1]


def _listed(source, room):
    """(the file to read, its files) of the zip in this file; no files when it is none."""
    for one in _zips(source, room):
        try:
            with zipfile.ZipFile(one) as archive:
                files, end = archive.infolist(), zipfile._EndRecData(one)
        except _BROKEN:
            continue
        entries = [entry for entry in files if not entry.is_dir()]
        begins = end[zipfile._ECD_LOCATION] - end[zipfile._ECD_SIZE] - (76 if end[zipfile._ECD_SIGNATURE] == b'PK\x06\x06' else 0)
        # The end says how many files there are and where the list begins. When Python read fewer, or a list stands at another place, others may
        # read something else. Only bytes before the zip move the place too; then no list stands there.
        if (len(files) != end[zipfile._ECD_ENTRIES_TOTAL] or (begins != end[zipfile._ECD_OFFSET] and _at(one, end[zipfile._ECD_OFFSET]) == LISTED)
                or not _named_alike(one, files)):
            entries += _records(one, room)
        return one, entries
    source.seek(0)
    if source.read(4) == ZIP or zipfile.is_zipfile(source):
        return source, list(_records(source, room))
    return source, []


def _in_zip(source, room, depth=1):
    """All names come first, also the ones of locked files: neither a password nor another problem before it hides a program. Of
    each file only the beginning is unpacked, and of a zip or an older Office file as much as `Room.one`."""
    if depth > ZIP_DEPTH:
        room.unseen = True
        return None
    one, entries = _listed(source, room)
    named = _once(entries)
    room.names -= len(named)
    document = bool(entries) and entries[0].filename == 'mimetype'
    for entry in named:
        kind = by_name(entry.filename)
        # LibreOffice keeps the scripts of a document in this folder: they are its macros.
        if kind and not (document and kind in ('py', 'js') and entry.filename.startswith('Scripts/')):
            if kind not in WORDS_TOO or entry.flag_bits & 0x1 or not _only_an_address(entry.filename, kind, _first(one, entry)):
                return kind
    seen = set()
    for entry in entries:
        # A place is unpacked again only when another line says another packing or size of it: one of them may be false.
        place = entry.header_offset, entry.compress_type, entry.compress_size
        if entry.flag_bits & 0x1 or place in seen:
            continue
        seen.add(place)
        room.unseen |= room.bytes <= 0
        if room.bytes > 0:
            try:
                found = _entry(one, entry, room, depth)
            except MemoryError:
                room.short = 'memory'       # the next file may still be a program; without one this one counts as not checked
                continue
            except _BROKEN:
                continue        # this file cannot be read; the next one may be
            if found:
                return found
    return None


def _first(source, entry):
    """The first bytes of a file in a zip; when they cannot be read, bytes that excuse nothing. An empty file has none: the zip goes on at once."""
    try:
        head = _begins(source, entry, HEAD).getvalue()
        if not head:
            source.seek(entry.header_offset + 26)
            source.seek(sum(struct.unpack('<HH', source.read(4))), 1)
            if source.read(4)[2 * (entry.compress_type == zipfile.ZIP_DEFLATED):][:2] != b'PK' or entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                return b'#!'
        return head
    except _BROKEN:
        return b'#!'


def _begins(source, entry, most):
    """A file in a zip as an open file, unpacked up to so many bytes and held once; what its own list says of its size is not believed."""
    source.seek(entry.header_offset + 26)
    source.seek(sum(struct.unpack('<HH', source.read(4))), 1)
    left, out = entry.compress_size, io.BytesIO()
    if entry.compress_type == zipfile.ZIP_STORED:
        return io.BytesIO(source.read(min(left, most)))
    if entry.compress_type != zipfile.ZIP_DEFLATED:
        return out
    unzip = zlib.decompressobj(-15)
    try:
        while left > 0 and out.tell() < most and not unzip.eof:
            packed = unzip.unconsumed_tail or source.read(min(left, HEAD))
            if not packed:
                break
            left -= 0 if unzip.unconsumed_tail else len(packed)
            out.write(unzip.decompress(packed, most - out.tell()))
    except zlib.error:
        pass            # what was read of it counts
    return out


def _entry(source, entry, room, depth):
    url = _end_of(entry.filename)[0] == 'url'
    file = _begins(source, entry, HEAD)
    head = file.getvalue()
    if by_bytes(head):
        return 'content'
    whole = head.startswith((OLE, ZIP))
    if (whole or url) and len(head) == HEAD:
        most = min(room.one, max(HEAD, room.bytes)) if whole else URL_MAX
        file = _begins(source, entry, most)
        room.unseen |= whole and file.seek(0, io.SEEK_END) >= most
    room.bytes -= file.seek(0, io.SEEK_END)
    if url and _starter(file.getvalue()):
        return 'url'
    if head.startswith(OLE):
        return 'msi' if _installer(file) else None
    return _in_zip(file, room, depth + 1) if whole else None


def program(source, names, room=None):
    """What makes this open file a program or a zip with one: an ending of `KINDS`, `url`, `names` for too many of them, or `content` for the
    first bytes; None for every other file. `names`: every name the file goes by."""
    names = list(dict.fromkeys(names))
    if len(names) > NAMES_OF_ONE:
        return 'names'
    source.seek(0)
    head = source.read(HEAD)
    for name in names:
        if (kind := by_name(name)) and not _only_an_address(name, kind, head):
            return kind
    if by_bytes(head):
        return 'content'
    if any(_end_of(name)[0] == 'url' for name in names) and _starter(head + source.read(URL_MAX)):
        return 'url'
    try:
        if head.startswith(OLE):
            return 'msi' if _installer(source) else None
        return _in_zip(source, room or Room())
    except _BROKEN:
        return None
