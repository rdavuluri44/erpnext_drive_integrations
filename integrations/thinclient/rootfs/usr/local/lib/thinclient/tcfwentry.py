"""The PC's firmware boot entry for the thin client is named "Thin Client" (owner, 15 December 2026: "its not <company>
until its enrolled"). Replaces P206's brand-named entry (10 December 2026).

Entries made before were named by the image's brand name (the company's, or "Universal Client"). After an update has
started well, thinclient-stick calls relabel() once: every firmware entry that starts our loader and is not named
"Thin Client" is made again under that name, with the same loader on the same partition, put in the old entry's place
in BootOrder, and then the old entry is deleted. efibootmgr cannot rename an entry; making the new one before deleting
the old one means a stop half-way leaves one entry too many, never none.

Only our entries are touched:
  - \\EFI\\thinclient\\shimx64.efi (the office desktop's loader; nothing else uses that folder);
  - \\EFI\\BOOT\\BOOTX64.EFI only on a partition labelled TC_EFI (a PC whose disk was erased and written with the
    stick's layout, P233): that path is every disk's fallback loader, Windows' too, so elsewhere it is not ours.
Entries that Windows manages (made by install-thinclient.ps1 with bcdedit: their optional data names a BCD object)
are left alone: Windows keeps its own copy of them, and changing them under it could leave its record pointing at an
entry that is gone. The Windows installer renames them itself (an upgrade sets the description). They are reported.

Written with AI assistance (Claude Code).
"""
import re

BOOT_NAME = 'Thin Client'
DESKTOP_LOADER = '\\EFI\\thinclient\\shimx64.efi'
FALLBACK_LOADER = '\\EFI\\BOOT\\BOOTX64.EFI'
OUR_LABEL = 'TC_EFI'                 # the fallback loader is ours only on this partition
ENTRY = re.compile(r'^Boot(?P<num>[0-9A-Fa-f]{4})(?P<active>\*?)\s+(?P<rest>.*)$')
HD = re.compile(r'HD\((?P<part>\d+),GPT,(?P<uuid>[0-9A-Fa-f-]{36}),[^)]*\)', re.I)
FILE = re.compile(r'(?P<path>\\[^()\t\s]+?\.efi)', re.I)
WINDOWS_HEX = '4200430044004f0042004a00450043005400'   # "BCDOBJECT" in UTF-16, as efibootmgr shows raw data


def parse(text):
    """[{num, label, part, uuid, path, windows}] from `efibootmgr -v`; entries without a GPT partition are skipped."""
    out = []
    for line in text.splitlines():
        m = ENTRY.match(line.rstrip('\r'))
        if not m:
            continue
        rest = m.group('rest')
        hd = HD.search(rest)
        if not hd:
            continue
        label = rest[:hd.start()].rstrip('\t ').rstrip()
        tail = rest[hd.end():]
        f = FILE.search(tail)
        squeezed = tail.replace('.', '')
        out.append({'num': m.group('num').upper(), 'label': label, 'part': hd.group('part'),
                    'uuid': hd.group('uuid').lower(), 'path': f.group('path') if f else '',
                    'windows': 'BCDOBJECT' in squeezed or WINDOWS_HEX in tail.lower().replace(' ', '')})
    return out


def boot_order(text):
    for line in text.splitlines():
        if line.startswith('BootOrder:'):
            return [n.strip().upper() for n in line.split(':', 1)[1].split(',') if n.strip()]
    return []


def ours(entry, label_of):
    """True when the entry starts our loader (see the module's note). label_of(partuuid) -> the partition's label."""
    path = entry['path'].lower()
    if path == DESKTOP_LOADER.lower():
        return True
    return path == FALLBACK_LOADER.lower() and label_of(entry['uuid']) == OUR_LABEL


def new_order(order, old, new):
    """BootOrder with the new entry in the old one's place, each entry once."""
    out = []
    for num in order:
        num = new if num == old else num
        if num not in out:
            out.append(num)
    if new not in out:
        out.insert(0, new)
    return out


def relabel(efibootmgr, disk_of, label_of, log=print):
    """Rename our firmware entries to BOOT_NAME. efibootmgr(args) -> its output (raises on failure); disk_of(partuuid)
    -> (disk device, or '' when the partition is not here); label_of(partuuid) -> its file system label.
    Returns {'renamed': [(old, new)], 'windows': [num], 'missing': [num]}."""
    done = {'renamed': [], 'windows': [], 'missing': []}
    for entry in parse(efibootmgr(['-v'])):
        if not ours(entry, label_of) or entry['label'] == BOOT_NAME:
            continue
        if entry['windows']:
            done['windows'].append(entry['num'])
            log(f"boot entry {entry['num']} is managed by Windows: left as it is (its installer renames it)")
            continue
        disk = disk_of(entry['uuid'])
        if not disk:
            done['missing'].append(entry['num'])
            continue
        before = efibootmgr([])
        numbers = {e['num'] for e in parse(efibootmgr(['-v']))}
        efibootmgr(['-q', '-c', '-d', disk, '-p', entry['part'], '-L', BOOT_NAME, '-l', entry['path']])
        made = [e for e in parse(efibootmgr(['-v'])) if e['num'] not in numbers and e['label'] == BOOT_NAME
                and e['uuid'] == entry['uuid'] and e['path'].lower() == entry['path'].lower()]
        if len(made) != 1:
            raise RuntimeError(f"efibootmgr did not make the new entry for {entry['num']}")
        new = made[0]['num']
        efibootmgr(['-q', '-o', ','.join(new_order(boot_order(before), entry['num'], new))])
        efibootmgr(['-q', '-b', entry['num'], '-B'])
        done['renamed'].append((entry['num'], new))
        log(f"boot entry {entry['num']} ({entry['label']}) is now {new} ({BOOT_NAME}), in the same place in the order")
    return done
