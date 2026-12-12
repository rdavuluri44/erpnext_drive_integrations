"""systemd-boot's menu for the stick and the office desktop (P223; owner, 12 December 2026: "do this", for B and C
together, after the GRUB advisories of December 2026).

On a PC that starts the UEFI way, Debian's Microsoft-signed shim starts Debian's signed systemd-boot (it lies where
shim looks for its second stage, grubx64.efi), and systemd-boot starts the thin client's kernel, which shim checks.
systemd-boot reads only its own small files: no file systems other than FAT, no themes, no network. GRUB stays for
old BIOS PCs only (P221), where there is no Secure Boot.

systemd-boot's menu is a folder of small files (Type #1 entries, \\loader\\entries\\*.conf) and one settings file
(\\loader\\loader.conf). This module makes them from the state the stick already keeps (grubenv: the good slot, a
slot on trial and its tries, a boot-file set on trial). The entries are named so that systemd-boot's own order picks
the right one:

  tc-z3-boot-<S>+2-0   a new boot-file set on trial (P222): the good slot, started with tc_boot=next
  tc-z2-trial-<S>+2-0  a slot an update just wrote, on trial
  tc-z1-good-<S>       the good slot
  tc-z0-grub           only while a stick or desktop moves from GRUB to systemd-boot: GRUB, the way back
  tc-m2-install, tc-m1-remove   (a stick) the install program's two lines, never the default
  tc-m0-makestick               (a stick and a desktop, P226) "Make a new stick", never the default

systemd-boot sorts entries without a sort key by name, highest first, and puts entries with no tries left last.
"+2-0" is its boot counting: each start of the entry renames it (+1-1, then +0-2); one with +0 left is never
picked by default again. So a trial that does not start twice falls back to the good slot without anyone touching
the PC, as GRUB's tries did. The default is the first entry whose name matches "tc-z*"; the menu stays hidden
(timeout 0) on a stick and the thin client starts at once. Any key held while the stick starts shows the menu
(Shift alone sends no key to the firmware: hold Space).

Written with AI assistance (Claude).
"""
import os
import re

SLOT_DIR = 'EFI/thinclient/slots'      # a stick: each slot's kernel and start-up image, copied from TC_A and TC_B
ENTRIES = 'loader/entries'
LOADER_CONF = 'loader/loader.conf'
MARK = '# thinclient-sdboot'           # the first line of each file we write: ours, and nothing else is touched
DEFAULT = 'tc-z*'
NAME = re.compile(r'^tc-[a-z0-9]+(?:-[A-Za-z0-9]+)*$')
COUNTED = re.compile(r'^(?P<id>tc-[a-z0-9-]+?(?:-[AB])?)\+(?P<left>\d+)(?:-(?P<done>\d+))?\.conf$')
PLAIN = re.compile(r'^(?P<id>tc-[a-z0-9-]+?(?:-[AB])?)\.conf$')
TRIES = 2
# Keys a start adds to the command line; the rest is the version's own line (boot.tar's cmdline, or the running one).
OWN_KEYS = ('panic', 'live-media', 'live-media-path', 'tc_slot', 'tc_boot', 'tc_loader', 'tc_mode', 'tc_route',
            'tc_data', 'systemd.unit', 'vt.global_cursor_default', 'BOOT_IMAGE', 'initrd')
SDBOOT_MAGIC = b'.sdmagic'


def is_sdboot(blob):
    """True when an EFI program is systemd-boot (its .sdmagic section)."""
    return SDBOOT_MAGIC in blob[:4096] or b'#### LoaderInfo: systemd-boot' in blob


def base_cmdline(line):
    """The version's own command line: the running (or a set's) line without what a start adds."""
    words = []
    for word in line.split():
        key = word.split('=', 1)[0]
        if key in OWN_KEYS or word == 'toram':
            continue
        words.append(word)
    return ' '.join(words)


def _entry(title, version, linux, initrd, options):
    lines = [MARK, f'title {title}']
    if version:
        lines.append(f'version {version}')
    lines += [f'linux {linux}', f'initrd {initrd}', f'options {options}']
    return '\n'.join(lines) + '\n'


def _efi_entry(title, path):
    return '\n'.join([MARK, f'title {title}', f'efi {path}']) + '\n'


def stick_entries(state, cmdline, name, versions=None, grub_fallback=False):
    """{entry id: (tries or 0, text)} for a stick. state is grubenv's (slot, trial, boot_trial); cmdline maps a slot to
    its version's own command line; versions maps a slot to its version."""
    versions = versions or {}
    good = state.get('slot') or 'A'
    trial = state.get('trial') or ''

    def run(slot, boot, title):
        files = f'/{SLOT_DIR}/{slot}'
        options = (f'{cmdline.get(slot, "")} panic=10 live-media=/dev/disk/by-label/TC_{slot} tc_slot={slot} '
                   f'tc_boot={boot} tc_loader=sdboot').strip()
        return _entry(title, versions.get(slot, ''), f'{files}/vmlinuz', f'{files}/initrd.img', options)

    def tool(mode, title):
        files = f'/{SLOT_DIR}/{good}'
        options = (f'{cmdline.get(good, "")} live-media=/dev/disk/by-label/TC_{good} tc_mode={mode} '
                   'systemd.unit=thinclient-install.target vt.global_cursor_default=1').strip()
        return _entry(title, '', f'{files}/vmlinuz', f'{files}/initrd.img', options)

    out = {f'tc-z1-good-{good}': (0, run(good, 'current', name))}
    if trial in ('A', 'B') and trial != good:
        out[f'tc-z2-trial-{trial}'] = (TRIES, run(trial, 'current', f'{name} (new version)'))
    if state.get('boot_trial'):
        out[f'tc-z3-boot-{good}'] = (TRIES, run(good, 'next', f'{name} (new boot files)'))
    if grub_fallback:
        out['tc-z0-grub'] = (0, _efi_entry(f'{name} (GRUB)', '/EFI/thinclient/grub/grubx64.efi'))
    out['tc-m2-install'] = (0, tool('install', 'Install on this PC'))
    out['tc-m1-remove'] = (0, tool('remove', 'Remove from this PC'))
    out['tc-m0-makestick'] = (0, tool('makestick', 'Make a new stick'))   # P226
    return out


def desktop_entries(state, cmdline, name, data_uuid, versions=None):
    """{entry id: (tries or 0, text)} for an office desktop: on TC_DATA (systemd-boot's XBOOTLDR partition), each
    slot a folder there (live/, live-b/), the system copied into memory (toram)."""
    versions = versions or {}
    good = state.get('slot') or 'A'
    trial = state.get('trial') or ''
    folders = {'A': 'live', 'B': 'live-b'}

    def run(slot, boot, title):
        folder = folders[slot]
        options = (f'{cmdline.get(slot, "")} toram panic=10 live-media=/dev/disk/by-uuid/{data_uuid} '
                   f'live-media-path=/{folder} tc_route=desktop tc_slot={slot} tc_data={data_uuid} tc_boot={boot} '
                   'tc_loader=sdboot').strip()
        return _entry(title, versions.get(slot, ''), f'/{folder}/vmlinuz', f'/{folder}/initrd.img', options)

    def tool(mode, title):   # P226: no tc_slot, so the slot helpers, the vault and the private network stay off
        folder = folders[good]
        options = (f'{cmdline.get(good, "")} toram live-media=/dev/disk/by-uuid/{data_uuid} '
                   f'live-media-path=/{folder} tc_route=desktop tc_data={data_uuid} tc_mode={mode} '
                   'systemd.unit=thinclient-install.target vt.global_cursor_default=1').strip()
        return _entry(title, '', f'/{folder}/vmlinuz', f'/{folder}/initrd.img', options)

    out = {f'tc-z1-good-{good}': (0, run(good, 'current', name))}
    if trial in ('A', 'B') and trial != good:
        out[f'tc-z2-trial-{trial}'] = (TRIES, run(trial, 'current', f'{name} (new version)'))
    if state.get('boot_trial'):
        out[f'tc-z3-boot-{good}'] = (TRIES, run(good, 'next', f'{name} (new boot files)'))
    out['tc-m0-makestick'] = (0, tool('makestick', 'Make a new stick'))   # P226
    return out


def other_entries(esp):
    """{entry id: (0, text)}: one line for each other system's loader in this EFI partition's \\EFI\\<name>\\ (shim,
    else grub, else systemd-boot), as the desktop's GRUB menu offered them. Windows is found by systemd-boot itself
    ("auto-windows"). Loaders on other disks or partitions are not offered (systemd-boot starts only from its own)."""
    out = {}
    root = os.path.join(esp, 'EFI')
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    for folder in names:
        if folder.lower() in ('boot', 'microsoft', 'thinclient', 'thinclient-record', 'debian', 'linux', 'systemd'):
            continue
        for loader in ('shimx64.efi', 'grubx64.efi', 'systemd-bootx64.efi'):
            if os.path.isfile(os.path.join(root, folder, loader)):
                key = re.sub(r'[^a-z0-9]+', '', folder.lower())[:24] or 'other'
                out[f'tc-o-{key}'] = (0, _efi_entry(folder, f'/EFI/{folder}/{loader}'))
                break
    return out


def loader_conf(seconds=0, default=DEFAULT):
    """systemd-boot's settings: the wait (0: the menu stays hidden) and the default line. The editor is off, so the
    command line cannot be changed at the PC (no root shell from the menu); the random seed is not used."""
    seconds = int(seconds)
    lines = [MARK, f'timeout {seconds if seconds > 0 else 0}', f'default {default}', 'editor no',
             'auto-entries yes', 'auto-firmware yes', 'console-mode keep']
    return '\n'.join(lines) + '\n'


def existing(folder):
    """{entry id: file name} for our entries in a folder, boot counting included."""
    out = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for file_name in names:
        match = COUNTED.match(file_name) or PLAIN.match(file_name)
        if match:
            out[match.group('id')] = file_name
    return out


def tries_left(file_name):
    """None when the entry is not counted; else the tries it has left."""
    match = COUNTED.match(file_name)
    return int(match.group('left')) if match else None


def plan(folder, wanted):
    """What to write and remove so the folder holds exactly the wanted entries: [(action, name, text)].
    A counted entry that is already there keeps its file (its count is systemd-boot's) when its text is the same.
    Only our entries (tc-*) are ever touched."""
    have = existing(folder)
    actions = []
    for entry_id, (tries, text) in wanted.items():
        current = have.get(entry_id)
        if current:
            with open(os.path.join(folder, current), encoding='utf-8', errors='replace') as handle:
                same = handle.read() == text
            if same and (tries == 0) == (tries_left(current) is None):
                continue
            actions.append(('remove', current, ''))
        actions.append(('write', f'{entry_id}+{tries}-0.conf' if tries else f'{entry_id}.conf', text))
    for entry_id, file_name in have.items():
        if entry_id not in wanted:
            actions.append(('remove', file_name, ''))
    return actions


def bad(folder, entry_id):
    """True when the entry is there and has no tries left (systemd-boot will not pick it by default again)."""
    file_name = existing(folder).get(entry_id)
    return bool(file_name) and tries_left(file_name) == 0


def bless(folder, entry_id):
    """The entry started well: drop its count (rename to the plain name), as systemd-bless-boot does. Returns the
    (old, new) names, or None when there was nothing to do."""
    file_name = existing(folder).get(entry_id)
    if not file_name or tries_left(file_name) is None:
        return None
    return file_name, f'{entry_id}.conf'


def main(argv):
    """build_stick.sh and build_desktop.sh: write a new stick's or a bundle's systemd-boot files into a folder.

      tcsdboot.py stick FOLDER VERSION NAME CMDLINE-FILE
      tcsdboot.py desktop FOLDER VERSION NAME CMDLINE-FILE   (with @DATA_UUID@ left for the installer)
    """
    if len(argv) != 6 or argv[1] not in ('stick', 'desktop'):
        print(main.__doc__)
        return 2
    kind, folder, version, name, cmdline_file = argv[1:]
    with open(cmdline_file, encoding='utf-8') as handle:
        cmdline = base_cmdline(handle.read().strip())
    state = {'slot': 'A'}
    if kind == 'stick':
        entries = stick_entries(state, {'A': cmdline}, name, {'A': version})
        conf = loader_conf(0)
    else:
        entries = desktop_entries(state, {'A': cmdline}, name, '@DATA_UUID@', {'A': version})
        conf = loader_conf(int(os.environ.get('TC_MENU_SECONDS', '5')))
    os.makedirs(os.path.join(folder, ENTRIES), exist_ok=True)
    with open(os.path.join(folder, LOADER_CONF), 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(conf)
    for entry_id, (tries, text) in entries.items():
        file_name = f'{entry_id}+{tries}-0.conf' if tries else f'{entry_id}.conf'
        with open(os.path.join(folder, ENTRIES, file_name), 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(text)
    return 0


if __name__ == '__main__':
    import sys
    sys.exit(main(sys.argv))
