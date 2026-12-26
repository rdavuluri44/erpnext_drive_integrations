"""A file that comes in from a stranger (P397): its name, its kind and the virus scan. Without Frappe.

`check` says whether the file may be kept. Everything it cannot be sure of is a refusal: a program by its name or its
first bytes, one inside a zip, a zip it cannot read, a virus, and a file the scanner could not be asked about. The
scanner is the shared one (P273); the ERP hands it the bytes over the scanner network, as the documents app does
(`integrations/dms/virus_scan.py`, which runs inside another image and so has its own copy; a test keeps the two
reading the scanner's answers alike).
"""
import hashlib
import os
import re
import socket
import struct
import unicodedata
import zipfile
from collections import namedtuple

SCANNER_HOST = os.environ.get('CLOUD_SCANNER_HOST', 'clamav')
SCANNER_PORT = int(os.environ.get('CLOUD_SCANNER_PORT', '3310'))
SCAN_SECONDS = 45          # the scanner answers after about 28 s while it reloads its signatures
CHUNK = 1 << 16
NAME_MAX = 150
ZIP_NAMES_MAX = 10000
CLEAN, INFECTED, NOT_SCANNED = 'clean', 'infected', 'not_scanned'

# Programs and scripts of Windows, macOS, Linux and Android; web pages (fake sign-ins); Office files with macros; disk
# images and archives whose names cannot be read here. A zip is taken: its names are read.
REFUSED_KINDS = tuple(sorted(set('''
 exe com scr pif msi msix msixbundle appx appxbundle msp mst dll sys drv cpl ocx bat cmd ps1 psm1 psd1 ps1xml vbs vbe
 js jse mjs ws wsf wsh wsc hta jar jnlp reg inf scf lnk url website desktop chm hlp gadget application appref-ms msc
 settingcontent-ms library-ms search-ms searchconnector-ms xll wll xla xlam ppam docm dotm xlsm xltm xlsb pptm potm
 ppsm sldm app command pkg dmg workflow scpt sh bash zsh csh ksh run bin deb rpm appimage flatpak flatpakref snap elf
 so py pyw pyz pl rb php apk apks xapk aab ipa iso img vhd vhdx vmdk wim cab ace arj lzh 7z rar tar gz tgz bz2 tbz xz
 txz zst html htm xhtml shtml mht mhtml svg one onepkg'''.split())))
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


def content_problem(path):
    """(`refused_kind` or `locked_archive`, detail) for what the bytes say, or (None, ''). The name plays no part."""
    with open(path, 'rb') as stream:
        start = stream.read(16)
    if start.startswith(_STARTS):
        return 'refused_kind', 'first bytes'
    if not zipfile.is_zipfile(path):
        return ('locked_archive', 'damaged') if start.startswith((b'PK\x03\x04', b'PK\x05\x06')) else (None, '')
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, NotImplementedError, ValueError, OSError, struct.error):
        return 'locked_archive', 'damaged'
    if len(entries) > ZIP_NAMES_MAX:
        return 'locked_archive', 'too many files'
    for entry in entries:
        if entry.flag_bits & 0x1:
            return 'locked_archive', 'password'
        inner = clean_name(entry.filename).lower()
        # Office files are zips: printer settings and embedded objects are .bin; vbaProject.bin is a macro.
        if entry.is_dir() or (inner.endswith('.bin') and not inner.startswith('vbaproject')):
            continue
        if refused_name(inner):
            return 'refused_kind', 'in the zip: ' + refused_name(inner)
        if inner.endswith('.zip'):      # it would hide its names from this check
            return 'locked_archive', 'zip in a zip'
    return None, ''


def scan(path, host=None, port=None, timeout=SCAN_SECONDS):
    """(`clean`, ''), (`infected`, the virus's name) or (`not_scanned`, why). Never raises for the scanner."""
    reply = b''
    try:
        with socket.create_connection((host or SCANNER_HOST, port or SCANNER_PORT), timeout=timeout) as conn, \
                open(path, 'rb') as stream:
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


def read_answer(reply):
    text = reply.rstrip(b'\0').decode('utf-8', 'replace').strip()
    if text.endswith(' FOUND'):
        return INFECTED, text[:-len(' FOUND')].split(':', 1)[-1].strip()[:120] or 'unknown'
    if text.endswith(': OK'):
        return CLEAN, ''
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


def check(path, name):
    """Whether a file under this (cleaned) name may be kept: `problem` is None, `refused_kind`, `locked_archive`,
    `infected` or `not_scanned`; `detail` is for the record, never for a stranger. A refused kind is not scanned."""
    sha256, size = fingerprint(path)
    kind = refused_name(name)
    problem, detail = ('refused_kind', kind) if kind else content_problem(path)
    if not problem:
        said, detail = scan(path)
        problem = None if said == CLEAN else said
    return Checked(problem, detail, sha256, size)
