"""What a file is (P182): its bytes decide, its name only picks within what the bytes allow. `x.pdf` that is a zip is an archive.

`family(head)` and `describe(name, family)` are plain Python; `remember` and `known` keep the family by the file's SHA-256, so that a card
needs no look into Drive."""
import re

HEAD = 4096     # what `family` needs of a file
KIND = 'File Kind'

PROGRAM = (b'MZ', b'\x7fELF', b'#!', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa\xce', b'\xfe\xed\xfa\xcf', b'\xce\xfa\xed\xfe',
           b'\xcf\xfa\xed\xfe', b'L\x00\x00\x00\x01\x14\x02\x00', b'dex\n')
_ARCHIVE = (b'Rar!\x1a\x07', b"7z\xbc\xaf'\x1c", b'MSCF', b'\x1f\x8b', b'BZh', b'\xfd7zXZ\x00')
_PICTURES = ((b'\xff\xd8\xff', 'jpeg'), (b'\x89PNG\r\n\x1a\n', 'png'), (b'GIF87a', 'gif'), (b'GIF89a', 'gif'),
             (b'II*\x00', 'tiff'), (b'MM\x00*', 'tiff'))
# (type, kind) of what is told by the bytes alone.
_TOLD = {'pdf': ('application/pdf', 'pdf'), 'jpeg': ('image/jpeg', 'picture'), 'png': ('image/png', 'picture'),
         'gif': ('image/gif', 'picture'), 'webp': ('image/webp', 'picture'), 'bmp': ('image/bmp', 'picture'),
         'tiff': ('image/tiff', 'picture'), 'heic': ('image/heic', 'picture'), 'dwg': ('image/vnd.dwg', 'drawing'),
         'archive': ('application/octet-stream', 'archive'), 'sound': ('application/octet-stream', 'sound'),
         'video': ('application/octet-stream', 'video'), 'program': ('application/octet-stream', 'other')}
_OOXML = 'application/vnd.openxmlformats-officedocument.'
_ODF = 'application/vnd.oasis.opendocument.'
# What a name may add: by family, its ending -> (type, kind).
_NAMED = {
    'zip': {'docx': (_OOXML + 'wordprocessingml.document', 'document'), 'xlsx': (_OOXML + 'spreadsheetml.sheet', 'sheet'),
            'pptx': (_OOXML + 'presentationml.presentation', 'slides'), 'odt': (_ODF + 'text', 'document'),
            'ods': (_ODF + 'spreadsheet', 'sheet'), 'odp': (_ODF + 'presentation', 'slides'),
            'docm': ('application/octet-stream', 'document'), 'xlsm': ('application/octet-stream', 'sheet'),
            'xlsb': ('application/octet-stream', 'sheet'), 'pptm': ('application/octet-stream', 'slides')},
    'ole': {'doc': ('application/msword', 'document'), 'xls': ('application/vnd.ms-excel', 'sheet'),
            'ppt': ('application/vnd.ms-powerpoint', 'slides'), 'rvt': ('application/octet-stream', 'drawing'),
            'rfa': ('application/octet-stream', 'drawing')},
    'text': {'csv': ('text/csv', 'sheet'), 'tsv': ('text/tab-separated-values', 'sheet'), 'rtf': ('application/rtf', 'document'),
             'dxf': ('image/vnd.dxf', 'drawing'), 'step': ('model/step', 'drawing'), 'stp': ('model/step', 'drawing'),
             'ifc': ('application/octet-stream', 'drawing'), 'txt': ('text/plain', 'document'), 'log': ('text/plain', 'document'),
             'md': ('text/plain', 'document')},
}
_BARE = {'zip': ('application/zip', 'archive')}
OTHER = ('application/octet-stream', 'other')
# What the phone app shows by itself. Everything else opens on a computer only: nothing makes a PDF of it today.
_APP = frozenset(('image/jpeg', 'image/png', 'image/webp', 'image/gif', 'application/pdf', 'text/plain'))
SHOW = ('app', 'preview', 'computer')


def family(head):
    """What the first bytes say, one word; `other` when they say nothing."""
    head = bytes(head or b'')[:HEAD]
    for start, word in _PICTURES:
        if head.startswith(start):
            return word
    if head.startswith(PROGRAM):
        return 'program'
    if head[:1024].lstrip(b'\xef\xbb\xbf \t\r\n').startswith(b'%PDF-'):
        return 'pdf'
    if head.startswith((b'PK\x03\x04', b'PK\x05\x06')):
        return 'zip'
    if head.startswith(b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'):
        return 'ole'
    if head.startswith(_ARCHIVE) or head[257:262] == b'ustar':
        return 'archive'
    if re.match(rb'AC10[0-9]{2}', head):
        return 'dwg'
    if head.startswith(b'RIFF'):
        return {b'WEBP': 'webp', b'WAVE': 'sound', b'AVI ': 'video'}.get(head[8:12], 'other')
    if head[4:8] == b'ftyp':
        return 'heic' if head[8:12] in (b'heic', b'heix', b'mif1', b'msf1') else 'sound' if head[8:11] == b'M4A' else 'video'
    if head.startswith((b'ID3', b'fLaC', b'OggS')):
        return 'sound'
    if head.startswith(b'\x1aE\xdf\xa3'):
        return 'video'
    if head.startswith(b'BM') and head[6:10] == b'\x00' * 4:
        return 'bmp'
    if head and not re.search(rb'[\x00-\x08\x0e-\x1a\x1c-\x1f]', head):
        return 'text'
    return 'other'


def describe(name, word):
    """{type, kind, show} of a file. `word` is its family, or None when nobody has read it: then the name says what the icon is, and the file
    opens on a computer only."""
    ending = str(name or '').rpartition('.')[2].lower()
    if word:
        kind = _TOLD.get(word) or _NAMED.get(word, {}).get(ending) or _BARE.get(word, OTHER)
        return {'type': kind[0], 'kind': kind[1], 'show': 'app' if kind[0] in _APP else 'computer'}
    guess = {'jpg': 'jpeg', 'tif': 'tiff', 'heif': 'heic'}.get(ending, ending)
    kind = _TOLD.get(guess) if guess not in ('archive', 'sound', 'video', 'program') else None
    for named in _NAMED.values():
        kind = kind or named.get(ending)
    kind = kind or (_BARE['zip'] if ending == 'zip' else OTHER)
    return {'type': kind[0], 'kind': kind[1], 'show': 'computer'}


class Head:
    """Keeps the first bytes of what is written through it."""

    def __init__(self, into=None):
        self.into, self.bytes = into, b''

    def write(self, piece):
        if len(self.bytes) < HEAD:
            self.bytes += piece[:HEAD - len(self.bytes)]
        if self.into is not None:
            self.into.write(piece)


# ---------- kept by the file's content ----------

def remember(sha256, head):
    """Whoever has just read a file says what it starts with. The same content has the same line."""
    import frappe
    from erpnext_drive_integrations.file_links import service
    word = family(head)
    if re.fullmatch(r'[0-9a-f]{64}', str(sha256 or '')) and frappe.db.exists('DocType', KIND) and not frappe.db.exists(KIND, sha256):
        try:
            service._insert(frappe.get_doc({'doctype': KIND, 'sha256': sha256, 'family': word}))
        except frappe.DuplicateEntryError:
            pass        # another call read the same file just now
    return word


def remember_file(sha256, path):
    with open(path, 'rb') as stream:
        return remember(sha256, stream.read(HEAD))


def known(sums):
    """{sha256: family} of those that are known."""
    import frappe
    sums = sorted({one for one in sums if one})
    if not sums or not frappe.db.exists('DocType', KIND):
        return {}
    return {row['sha256']: row['family'] for row in frappe.get_all(KIND, filters={'sha256': ['in', sums]}, fields=['sha256', 'family'], limit=0)}
