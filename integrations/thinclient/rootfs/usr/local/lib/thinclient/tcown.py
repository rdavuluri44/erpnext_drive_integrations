"""The partitions of the device this start came from (P274; owner, 16 December 2026: "Into this update").

Thin-client sticks and the PC disks that "Erase this PC and install the thin client only" writes carry the same
partition names (TC_EFI, TC_A, TC_B, TC_DATA, TC_VAULT, TC_INSTALL). Found by name alone, a stick started on such a PC,
or two sticks in at one start, could run one device's kernel with the other device's system, data and vault. So every
start uses only the partitions of the device it started from:

  * the loader says which EFI partition it started from: systemd-boot in its own EFI variable (LoaderDevicePartUUID),
    GRUB on the kernel command line (tc_esp=, the partition's ID as GRUB reads it on the disk it started from);
  * the start-up image (live-boot's 0032-thinclient-own-device) takes the slot partition of that disk, by its name;
  * the running system then finds every other partition (TC_EFI, TC_DATA, TC_VAULT, the other slot, TC_INSTALL) on the
    disk of the slot live-boot mounted (/run/live/medium), by its name on that disk; this module.

Sticks written from the downloaded image are copies of one image, so they also share their partition IDs. The first
good start of such a stick gives its own disk new IDs (new_ids: the GPT's disk and partition GUIDs, both copies of the
table, nothing else), once; the stick's state file then says so (IDS_KEY). An erase-installed disk and a stick made by
"Make a new stick" have their own IDs from the start (sgdisk made the table), and a disk keeps them: its firmware entry
names its EFI partition by its ID.

An office desktop (the thin client next to Windows, tc_route=desktop) is not concerned: its menu names its TC_DATA by
its own ID (tc_data=) since P195.

Written with AI assistance (Claude Code).
"""
import os
import struct
import uuid
import zlib

MEDIUM = os.environ.get('THINCLIENT_MEDIUM', '/run/live/medium')
MOUNTS = os.environ.get('THINCLIENT_MOUNTS', '/proc/self/mounts')
SYS_BLOCK = os.environ.get('THINCLIENT_SYS_BLOCK', '/sys/class/block')
DEV = '/dev'
IDS_KEY = 'tc_ids'           # a stick's grubenv: "own" once new_ids gave it its own partition IDs
IDS_OWN = 'own'
NAMES = ('TC_EFI', 'TC_A', 'TC_B', 'TC_DATA', 'TC_VAULT', 'TC_INSTALL', 'TC_BIOS')
GPT_SIGNATURE = b'EFI PART'


def fallback(label):
    """The old way, by name on any disk: only when the start device is not known (an office desktop's tools, a test)."""
    if label == 'TC_VAULT':   # raw (a LUKS vault): it has no file system name, only its partition name
        return '/dev/disk/by-partlabel/TC_VAULT'
    return f'/dev/disk/by-label/{label}'


def mount_source(path, mounts=MOUNTS):
    """The device mounted at path ('' when nothing is): the last line of the mount table for it."""
    found = ''
    try:
        with open(mounts, encoding='utf-8', errors='replace') as handle:
            for line in handle:
                fields = line.split()
                if len(fields) >= 2 and fields[1].replace('\\040', ' ') == path and fields[0].startswith('/dev/'):
                    found = fields[0]
    except OSError:
        return ''
    return found


def disk_of(device, sys_block=SYS_BLOCK):
    """The name of the whole disk a partition is on (sdb for /dev/sdb2, nvme0n1 for /dev/nvme0n1p2), '' if not a
    partition."""
    name = os.path.basename(os.path.realpath(device)) if device else ''
    entry = os.path.join(sys_block, name)
    if not name or not os.path.exists(os.path.join(entry, 'partition')):
        return ''
    return os.path.basename(os.path.dirname(os.path.realpath(entry)))


def partitions(disk, sys_block=SYS_BLOCK):
    """{partition name in the GPT: /dev path} of one disk, from the kernel's own list (its PARTNAME)."""
    out = {}
    if not disk:
        return out
    base = os.path.realpath(os.path.join(sys_block, disk))
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return out
    for name in names:
        if not name.startswith(disk) or name == disk:
            continue
        try:
            with open(os.path.join(base, name, 'uevent'), encoding='utf-8', errors='replace') as handle:
                values = dict(line.rstrip('\n').split('=', 1) for line in handle if '=' in line)
        except OSError:
            continue
        label = values.get('PARTNAME', '')
        if label and label not in out:
            out[label] = os.path.join(DEV, values.get('DEVNAME') or name)
    return out


def own_disk(medium=MEDIUM, mounts=MOUNTS, sys_block=SYS_BLOCK):
    """The whole disk the running system started from (its slot, mounted by live-boot), as '/dev/sdb'; '' if unknown."""
    disk = disk_of(mount_source(medium, mounts), sys_block)
    return os.path.join(DEV, disk) if disk else ''


def own_partition(label, medium=MEDIUM, mounts=MOUNTS, sys_block=SYS_BLOCK):
    """The partition named label on the disk this start came from; by its name anywhere only when that disk is not
    known. Never a namesake on another disk when it is known: '' then if this disk has no such partition."""
    disk = disk_of(mount_source(medium, mounts), sys_block)
    if not disk:
        return fallback(label)
    return partitions(disk, sys_block).get(label, '')


# ---------- new partition IDs for a stick written from the image ----------

def _crc(blob):
    return zlib.crc32(blob) & 0xffffffff


def _header(blob):
    """(fields) of a GPT header, or None when it is not one (signature or its checksum wrong)."""
    if len(blob) < 92 or blob[:8] != GPT_SIGNATURE:
        return None
    size = struct.unpack_from('<I', blob, 12)[0]
    if size < 92 or size > len(blob):
        return None
    check = bytearray(blob[:size])
    check[16:20] = b'\0\0\0\0'
    if _crc(bytes(check)) != struct.unpack_from('<I', blob, 16)[0]:
        return None
    current, backup = struct.unpack_from('<QQ', blob, 24)
    entries_lba, count, entry_size = struct.unpack_from('<QII', blob, 72)
    return {'size': size, 'current': current, 'backup': backup, 'entries': entries_lba, 'count': count,
            'entry_size': entry_size, 'entries_crc': struct.unpack_from('<I', blob, 88)[0]}


def _new_header(blob, size, disk_guid, entries_crc):
    out = bytearray(blob[:size])
    out[56:72] = disk_guid
    struct.pack_into('<I', out, 88, entries_crc)
    out[16:20] = b'\0\0\0\0'
    struct.pack_into('<I', out, 16, _crc(bytes(out)))
    return bytes(out) + blob[size:]


def read_ids(path, sector=512):
    """(disk GUID, [partition GUIDs in use]) of a GPT disk (or image file), as lower-case text; None if no GPT."""
    with open(path, 'rb') as handle:
        handle.seek(sector)
        head = _header(handle.read(sector))
        if not head:
            return None
        handle.seek(sector)
        disk = str(uuid.UUID(bytes_le=handle.read(sector)[56:72]))
        handle.seek(head['entries'] * sector)
        table = handle.read(head['count'] * head['entry_size'])
    parts = []
    for i in range(head['count']):
        entry = table[i * head['entry_size']:(i + 1) * head['entry_size']]
        if entry[:16] != b'\0' * 16:
            parts.append(str(uuid.UUID(bytes_le=entry[16:32])))
    return disk, parts


def new_ids(path, sector=512, make=uuid.uuid4):
    """New GUIDs for the disk and each partition in use, in both copies of the GPT (backup first, then the primary,
    each with its checksums); names, types, places, attributes and the protective MBR (with GRUB's start code) stay as
    they are. Refuses (ValueError) a disk whose two tables are not whole and the same, leaving it untouched. Returns
    (old, new) as read_ids gives them."""
    before = read_ids(path, sector)
    with open(path, 'r+b', buffering=0) as disk:
        def read(length, at):
            disk.seek(at)
            return disk.read(length)

        def write(blob, at):
            disk.seek(at)
            disk.write(blob)

        primary_blob = read(sector, sector)
        primary = _header(primary_blob)
        if not primary:
            raise ValueError('no whole GPT on this disk')
        backup_blob = read(sector, primary['backup'] * sector)
        backup = _header(backup_blob)
        if not backup or backup['current'] != primary['backup'] or backup['count'] != primary['count'] or \
                backup['entry_size'] != primary['entry_size']:
            raise ValueError('the backup GPT is not whole')
        length = primary['count'] * primary['entry_size']
        table = read(length, primary['entries'] * sector)
        if _crc(table) != primary['entries_crc'] or read(length, backup['entries'] * sector) != table:
            raise ValueError('the two partition tables differ')
        if backup_blob[56:72] != primary_blob[56:72]:
            raise ValueError('the two partition tables name different disks')
        new = bytearray(table)
        for i in range(primary['count']):
            at = i * primary['entry_size']
            if bytes(new[at:at + 16]) != b'\0' * 16:
                new[at + 16:at + 32] = make().bytes_le
        new = bytes(new)
        disk_guid = make().bytes_le
        crc = _crc(new)
        write(new, backup['entries'] * sector)
        write(_new_header(backup_blob, backup['size'], disk_guid, crc), primary['backup'] * sector)
        disk.flush()
        os.fsync(disk.fileno())
        write(new, primary['entries'] * sector)
        write(_new_header(primary_blob, primary['size'], disk_guid, crc), sector)
        disk.flush()
        os.fsync(disk.fileno())
    return before, read_ids(path, sector)


def sector_size(disk, sys_block=SYS_BLOCK):
    """The disk's logical sector size (512 when the kernel does not say)."""
    try:
        with open(os.path.join(sys_block, os.path.basename(disk), 'queue', 'logical_block_size'),
                  encoding='ascii') as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return 512
