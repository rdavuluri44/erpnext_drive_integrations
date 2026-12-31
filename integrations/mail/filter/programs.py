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
ZIP = b'PK\x03\x04'
_CODE = (b'\x7fELF', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf', b'\xce\xfa\xed\xfe', b'\xcf\xfa\xed\xfe',
         b'L\x00\x00\x00\x01\x14\x02\x00', b'dex\n', b'!<arch>\ndebian', b'\xed\xab\xee\xdb', b'xar!')
_INSTALLER = bytes.fromhex('84100c0000000000c000000000000046')       # the class an .msi has in its first directory entry
_LEADS_TO = re.compile(rb'(?im)^[ \t]*url[ \t]*=[ \t]*(\S*)')
_BROKEN = (zipfile.BadZipFile, zlib.error, NotImplementedError, RuntimeError, ValueError, OSError, EOFError, struct.error, OverflowError)


class Room:
    """How many names and bytes the zips of one mail may unfold to, and how much of one file inside a zip is held at a time."""

    def __init__(self, names=20000, size=64 << 20, one=16 << 20):
        self.names, self.bytes, self.one = names, size, one


def _end_of(name):
    """(the ending, the letters before it) of a name's last letters, without what nobody sees and Windows leaves out."""
    tail = re.split(r'[\\/]', name[-NAME_READ:])[-1]
    tail = ''.join(' ' if one.isspace() else one for one in tail if one.isspace() or unicodedata.category(one)[0] != 'C')
    before, dot, end = tail.strip(' .<>:"|?*').rpartition('.')
    return (end.strip().lower() if dot else ''), before


def by_name(name):
    """The ending that makes this name a program's, or None. The name counts as it is written and with its %20 as spaces."""
    for one in dict.fromkeys((name[-NAME_READ:], urllib.parse.unquote(name[-NAME_READ:]))):
        end, before = _end_of(one)
        spoken = urllib.parse.unquote(before)
        if end in KINDS and not (end in WORDS_TOO and (' ' in spoken or 'www.' in spoken.lower())):
            return end
    return None


def by_bytes(head):
    """Whether these first bytes are a program's, whatever its name. A text that begins with "MZ" or "#!" is a text."""
    return head.startswith(_CODE) or (head.startswith(b'MZ') and b'\0' in head[:64])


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
    end = zipfile._EndRecData(source)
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
        if names <= min(ZIP_NAMES, room.names) and size <= ZIP_LIST and start + size <= at and data[at - size:at - size + 4] == b'PK\x01\x02':
            lists += 1
            yield io.BytesIO(data[:at + 22 + more])


def _in_zip(source, room, depth=1):
    """All names come first, also the ones of locked files: neither a password nor another problem before it hides a program. Of
    each file only the beginning is unpacked, and of a zip or an older Office file as much as `Room.one`."""
    for one in _zips(source, room) if depth <= ZIP_DEPTH else ():
        try:
            with zipfile.ZipFile(one) as archive:
                entries = [entry for entry in archive.infolist() if not entry.is_dir()]
        except _BROKEN:
            continue
        room.names -= len(entries)
        document = bool(entries) and entries[0].filename == 'mimetype'
        for entry in entries:
            kind = by_name(entry.filename)
            # LibreOffice keeps the scripts of a document in this folder: they are its macros.
            if kind and not (document and kind in ('py', 'js') and entry.filename.startswith('Scripts/')):
                return kind
        for entry in entries:
            if not entry.flag_bits & 0x1 and room.bytes > 0:
                try:
                    found = _entry(one, entry, room, depth)
                except (*_BROKEN, MemoryError):
                    continue        # this file cannot be read; the next one may be
                if found:
                    return found
        return None
    return None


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
        file = _begins(source, entry, min(room.one, max(HEAD, room.bytes)) if whole else URL_MAX)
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
    for name in names:
        if kind := by_name(name):
            return kind
    source.seek(0)
    head = source.read(HEAD)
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
