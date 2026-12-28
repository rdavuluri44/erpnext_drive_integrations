"""The other systems on a PC that has the thin client next to them (P266; owner, 15 December 2026).

Used by thinclient-stick, which writes the start menu (P265: what the menu shows depends on how the PC started; P266:
on a PC with the thin client next to Windows or Linux, the Shift menu has a "Remove Windows from this PC" line for
each other system found), and by thinclient-remove-system, which removes one of them.

What counts as a system, looked at read-only (each partition set read-only in the kernel for the look, file systems
mounted read-only with no journal replay, as thinclient-erase-install does):
  - Windows: an NTFS partition holding Windows\\System32, or a BitLocker partition (it cannot be looked into);
  - Linux: a partition holding /etc/os-release (or /usr/lib/os-release; a btrfs root in @ or @root too).
Never looked at: the thin client's own partitions (TC_*), EFI system partitions, a partition that is mounted,
partitions on removable or USB disks (the stick, other sticks), swap, LVM, RAID and LUKS members (a Linux inside them is not recognised: it gets no
"Remove" line, and its boot line stays as before).

The names (owner, 15 December 2026: "the word 'windows' will be replaced by 'linux' if its linux. right?"): every
line and text says "Windows" or "Linux" as detected, and "the other system on this PC" when it cannot be told. Two
Windows get their versions ("Windows 10", "Windows 11", read from the kernel file's version); two Linux get their
names from os-release ("Linux (Ubuntu 24.04 LTS)").

What "Remove ... from this PC" deletes (owner: only that system's partitions and its firmware start entry; the thin
client's partitions, settings and approval stay; the freed space stays unused):
  - Windows: its own partition; when it is the only Windows on the PC, also the disk's Microsoft reserved and
    Windows recovery partitions, Windows' boot files (\\EFI\\Microsoft on the EFI partitions) and the firmware entries
    that start Windows Boot Manager. A second Windows keeps them: they start the other one too.
  - Linux: its root partition and the partitions its /etc/fstab names (never an EFI partition, never TC_*), its boot
    folder on the EFI partition (\\EFI\\<its id>, never \\EFI\\debian, \\EFI\\thinclient or \\EFI\\BOOT) and the firmware
    entries that start a loader in that folder.
Each partition's file-system signatures are wiped (wipefs) before its entry is deleted, so nothing finds it again.

Written with AI assistance (Claude Code).
"""
import contextlib
import os
import re
import struct
import tempfile

ESP_TYPE = 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b'
MSR_TYPE = 'e3c9e316-0b5c-4db8-817d-f92df00215ae'      # Microsoft reserved
WINRE_TYPE = 'de94bba4-06d1-4d40-a16a-bfd50179d6ac'    # Windows recovery
TC_LABELS = {'TC_EFI', 'TC_A', 'TC_B', 'TC_DATA', 'TC_VAULT', 'TC_INSTALL', 'TC_BIOS', 'TC_ROOM'}   # item 203: the open room
LINUX_FS = {'ext2', 'ext3', 'ext4', 'btrfs', 'xfs', 'f2fs', 'jfs', 'reiserfs', 'bcachefs'}
NEVER_OPEN = {'swap', 'crypto_luks', 'linux_raid_member', 'lvm2_member', 'bitlocker'}
NO_REPLAY = {'ext3': 'noload', 'ext4': 'noload', 'xfs': 'norecovery', 'btrfs': 'rescue=nologreplay'}
FS_TYPE = {'ntfs': 'ntfs3'}
UNKNOWN = 'the other system on this PC'
WINDOWS_BOOT = '\\EFI\\Microsoft\\Boot\\bootmgfw.efi'
KEEP_EFI = {'boot', 'debian', 'thinclient', 'thinclient-record', 'microsoft', 'linux', 'systemd'}
LSBLK = ['lsblk', '-J', '-b', '-p', '-o',
         'NAME,PATH,TYPE,SIZE,RM,RO,TRAN,PTTYPE,PARTTYPE,PARTUUID,UUID,LABEL,PARTLABEL,FSTYPE,MOUNTPOINTS']
VS_FIXED = b'\xbd\x04\xef\xfe'   # VS_FIXEDFILEINFO's signature in a Windows program's version resource


def flag(dev, key):
    return dev.get(key) in (True, 1, '1')


def removable(dev):
    return flag(dev, 'rm') or (dev.get('tran') or '') == 'usb'


def label(part):
    return part.get('label') or part.get('partlabel') or ''


def parttype(part):
    return (part.get('parttype') or '').lower()


def fstype(part):
    return (part.get('fstype') or '').lower()


def internal_disks(devices):
    """The PC's own disks: whole disks, not removable or USB, not loop, zram or optical."""
    return [d for d in devices if d.get('type') == 'disk' and not removable(d)
            and not (d.get('path') or '').startswith(('/dev/loop', '/dev/zram', '/dev/sr', '/dev/ram', '/dev/fd'))]


def part_number(part):
    match = re.search(r'(\d+)$', part.get('path') or '')
    return int(match.group(1)) if match else 0


# ---------- what a partition holds ----------

def os_release(text):
    match = re.search(r'^PRETTY_NAME="?([^"\n]{1,60})"?$', text, re.M) or re.search(r'^NAME="?([^"\n]{1,40})"?$',
                                                                                     text, re.M)
    return match.group(1).strip() if match else ''


def os_id(text):
    match = re.search(r'^ID="?([A-Za-z0-9._-]{1,40})"?$', text, re.M)
    return match.group(1).strip().lower() if match else ''


def read_small(path, size=65536):
    try:
        with open(path, 'rb') as handle:
            return handle.read(size).decode('utf-8', 'replace').replace('\r', '')
    except OSError:
        return ''


def find_ci(base, *parts):
    """base/parts..., letter case ignored (NTFS keeps it, Linux sees it); '' when not there."""
    path = base
    for part in parts:
        try:
            names = os.listdir(path)
        except OSError:
            return ''
        match = next((n for n in names if n.lower() == part.lower()), '')
        if not match:
            return ''
        path = os.path.join(path, match)
    return path


def windows_version(blob):
    """'Windows 11', 'Windows 10', 'Windows 8.1', 'Windows 8' or 'Windows 7' from ntoskrnl.exe's version resource;
    '' when it cannot be read."""
    at = blob.find(VS_FIXED)
    if at < 0 or len(blob) < at + 16:
        return ''
    ms, ls = struct.unpack_from('<II', blob, at + 8)
    major, minor, build = ms >> 16, ms & 0xFFFF, ls >> 16
    if major == 10:
        return 'Windows 11' if build >= 22000 else 'Windows 10'
    return {(6, 3): 'Windows 8.1', (6, 2): 'Windows 8', (6, 1): 'Windows 7'}.get((major, minor), '')


def found_in(folder):
    """{'kind', 'detail', 'id', 'fstab'} for a mounted partition, or {} when it holds no system."""
    system32 = find_ci(folder, 'Windows', 'System32')
    if system32 and os.path.isdir(system32):
        kernel = find_ci(system32, 'ntoskrnl.exe')
        blob = b''
        if kernel:
            with contextlib.suppress(OSError):
                with open(kernel, 'rb') as handle:
                    blob = handle.read(64 * 1024 * 1024)
        return {'kind': 'windows', 'detail': windows_version(blob), 'id': '', 'fstab': ''}
    for sub in ('', '@', '@root', 'root'):
        base = os.path.join(folder, sub) if sub else folder
        text = read_small(os.path.join(base, 'etc', 'os-release')) or read_small(os.path.join(base, 'usr', 'lib',
                                                                                              'os-release'))
        if os_release(text):
            return {'kind': 'linux', 'detail': os_release(text), 'id': os_id(text),
                    'fstab': read_small(os.path.join(base, 'etc', 'fstab'))}
    return {}


def look_inside(part, run):
    """What one partition holds, looked at read-only (run: a subprocess.run returning text); {} when nothing."""
    kind = fstype(part)
    if not kind or kind in NEVER_OPEN:
        return {}
    was = run(['blockdev', '--getro', part['path']], check=False).stdout.strip()
    if was != '1':
        run(['blockdev', '--setro', part['path']], check=False)
    try:
        with tempfile.TemporaryDirectory(prefix='thinclient-look.') as folder:
            options = ['ro', 'nosuid', 'nodev', 'noexec'] + ([NO_REPLAY[kind]] if kind in NO_REPLAY else [])
            command = ['mount', '-t', FS_TYPE.get(kind, kind), '-o', ','.join(options), part['path'], folder]
            if run(command, check=False).returncode != 0:
                return {}
            try:
                return found_in(folder)
            finally:
                run(['umount', folder], check=False)
    finally:
        if was != '1':
            run(['blockdev', '--setrw', part['path']], check=False)


# ---------- the systems on a PC ----------

def fstab_parts(text, disk_parts):
    """The partitions a Linux's /etc/fstab names (UUID=, PARTUUID=, LABEL=, PARTLABEL= or a /dev/disk/by-* path) that
    are its own: Linux file systems and swap only, never one mounted under /mnt, /media or /run (a shared data
    partition, Windows' C: mounted in Linux), never an EFI partition."""
    out = []
    for line in text.splitlines():
        fields = line.split()
        if not fields or fields[0].startswith('#'):
            continue
        where = fields[1] if len(fields) > 1 else ''
        if where.startswith(('/mnt', '/media', '/run', '/boot/efi', '/efi')):
            continue
        spec = fields[0]
        key, _, value = spec.partition('=')
        if spec.startswith('/dev/disk/by-'):
            key, value = {'uuid': 'UUID', 'partuuid': 'PARTUUID', 'label': 'LABEL',
                          'partlabel': 'PARTLABEL'}.get(spec.split('/')[3][3:], ''), spec.rsplit('/', 1)[1]
        field = {'UUID': 'uuid', 'PARTUUID': 'partuuid', 'LABEL': 'label', 'PARTLABEL': 'partlabel'}.get(key)
        if not field or not value:
            continue
        value = value.strip('"').lower()
        for part in disk_parts:
            if (part.get(field) or '').lower() == value and part not in out and (fstype(part) in LINUX_FS
                                                                                  or fstype(part) == 'swap'):
                out.append(part)
    return out


def removable_part(part):
    """A partition "Remove ..." may delete: never ours, never an EFI partition, never one that is mounted."""
    return (label(part) not in TC_LABELS and parttype(part) != ESP_TYPE
            and not [m for m in part.get('mountpoints') or [] if m])


def find(devices, run, look=None):
    """The other systems on the PC's own disks: [{'key', 'kind', 'name', 'detail', 'id', 'disk', 'part', 'parts'}],
    Windows first, then Linux, each in disk order. 'key' is the main partition's PARTUUID (what the menu line passes,
    tc_os=); 'parts' the partitions "Remove" deletes (before the only-Windows extras, see plan())."""
    look = look or (lambda part: look_inside(part, run))
    found = []
    all_parts = [c for d in internal_disks(devices) for c in d.get('children') or []]
    for disk in internal_disks(devices):
        for part in disk.get('children') or []:
            if label(part) in TC_LABELS or parttype(part) == ESP_TYPE or not part.get('partuuid'):
                continue
            if [m for m in part.get('mountpoints') or [] if m]:
                continue   # in use: never set read-only or mounted again for a look (and never removed)
            if fstype(part) == 'bitlocker':
                what = {'kind': 'windows', 'detail': '', 'id': '', 'fstab': ''}
            elif fstype(part) in LINUX_FS or fstype(part) == 'ntfs':
                what = look(part)
            else:
                continue
            if not what:
                continue
            system = {'key': part['partuuid'].lower(), 'kind': what['kind'], 'detail': what.get('detail', ''),
                      'id': what.get('id', ''), 'disk': disk, 'part': part, 'parts': [part]}
            if what['kind'] == 'linux':
                for extra in fstab_parts(what.get('fstab', ''), all_parts):
                    if extra not in system['parts'] and removable_part(extra):
                        system['parts'].append(extra)
            found.append(system)
    # A partition another system holds as its own root is never deleted with this one.
    roots = {s['part']['path'] for s in found}
    for system in found:
        system['parts'] = [p for p in system['parts'] if p is system['part'] or p['path'] not in roots]
    found.sort(key=lambda s: 0 if s['kind'] == 'windows' else 1)
    name_them(found)
    return found


def name_them(systems):
    """Each system's name for the menu and the screens (see the module's note)."""
    kinds = [s['kind'] for s in systems]
    for system in systems:
        if system['kind'] == 'windows':
            several = kinds.count('windows') > 1
            system['name'] = (system['detail'] or 'Windows') if several else 'Windows'
        elif system['kind'] == 'linux':
            several = kinds.count('linux') > 1
            system['name'] = f"Linux ({system['detail']})" if several and system['detail'] else 'Linux'
        else:
            system['name'] = UNKNOWN
    seen = {}
    for system in systems:   # two the same (two Windows 11): their partition numbers tell them apart
        seen.setdefault(system['name'], []).append(system)
    for name, same in seen.items():
        if len(same) > 1:
            for system in same:
                system['name'] = f"{name} ({os.path.basename(system['part']['path'])})"
    return systems


def plan(system, systems):
    """What "Remove <name> from this PC" deletes: {'parts': [partition dicts], 'efi': [EFI folder names],
    'entries': a test for a firmware entry's loader path}. Windows' shared parts go only with the last Windows."""
    parts = list(system['parts'])
    efi, loaders = [], []
    if system['kind'] == 'windows':
        alone = sum(1 for s in systems if s['kind'] == 'windows') == 1
        if alone:
            for part in system['disk'].get('children') or []:
                if parttype(part) in (MSR_TYPE, WINRE_TYPE) and removable_part(part) and part not in parts:
                    parts.append(part)
            efi.append('Microsoft')
            loaders.append(WINDOWS_BOOT.lower())
    elif system['kind'] == 'linux' and system.get('id') and system['id'] not in KEEP_EFI:
        others = [s for s in systems if s is not system and s['kind'] == 'linux' and s.get('id') == system['id']]
        if not others:   # two Ubuntus share \EFI\ubuntu: it stays while one is left
            efi.append(system['id'])
            loaders.append(f"\\efi\\{system['id']}\\")
    return {'parts': parts, 'efi': efi,
            'entries': lambda path: bool(path) and any(path.lower() == l or path.lower().startswith(l)
                                                       for l in loaders)}


def line_title(name):
    """The menu line (owner, 15 December 2026: "Remove Windows from this PC")."""
    return f'Remove {name} from this PC'
