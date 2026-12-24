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
  tc-o*, tc-ow-windows   (an office desktop, only when the admin's boot_menu.default is "other", P249 and P296) the
                         PC's other systems
Before P296 the stick and the desktop also had tool lines here (tc-m* Check, Install, Erase, Make a new stick, tc-l0
Reset, tc-k* Remove); they are our own menu's lines now (thinclient-menu), and a refresh removes the old files.

P265 (owner, 15 December 2026: "ok, agreed. add it to next update"): the menu shows only what applies to how the PC
started. A stick: Thin Client, Install on this PC (keep Windows), Erase this PC and install the thin client only, Remove
the thin client from this PC (only if it is installed on this PC), Make a new stick, Reset this thin client. The PC's
own disk next to Windows or Linux (a desktop): Thin Client, its other systems, Make a new stick, Reset this thin
client, Remove the thin client from this PC, Remove <system> from this PC (P266). The PC's own disk with the thin client
only (a disk erased and written by "Erase this PC and install the thin client only", or a desktop whose other system
was removed): Thin Client, Make a new stick, Reset this thin client. (The stick's "This PC's own system" line is GRUB's,
on old BIOS PCs: systemd-boot cannot start a program on another disk.)

Menu change in the P274 update (owner, 16 December 2026: "agreed. add it to this update"): the two removal lines
move from the PC's own menu to the stick's. A PC with the thin client next to Windows or Linux, started from its own
disk: Thin Client, its other systems, Make a new stick, Reset this thin client (no "Remove" line). The same PC started
from a thin-client stick: the stick's usual lines, plus "Remove the thin client from this PC" and "Remove Windows from
this PC" (one for each other system found, named as found). A stick on a PC without another system next to the thin
client, or with nothing installed: the stick's usual lines only. This replaces the stick's line "Remove the thin client
from this PC" that was shown whenever the thin client was installed on the PC (P265) and the desktop's own "Remove"
lines (P265, P266).

P266 (owner, 15 December 2026: "keep 'Thin Client'"): every line that starts the thin client is called "Thin Client",
also a new version on trial and new boot files on trial. systemd-boot shows two lines with the same name with their
versions ("Thin Client (20261216)"); the hidden menu starts the trial by itself and its line goes once it is marked
good. systemd-boot has no hidden lines, so while a new version is on trial, the Shift menu shows the previous one too.

systemd-boot sorts entries without a sort key by name, highest first, and puts entries with no tries left last.
"+2-0" is its boot counting: each start of the entry renames it (+1-1, then +0-2); one with +0 left is never
picked by default again. So a trial that does not start twice falls back to the good slot without anyone touching
the PC, as GRUB's tries did. The default is the first entry whose name matches "tc-z*"; the menu stays hidden
(timeout 0) on a stick, and on an office desktop at its default wait of 0 seconds (P249), and the thin client starts
at once. Any key held while the PC starts shows the menu (Shift alone sends no key to the firmware: hold Space).

P249 (owner, 14 December 2026: yes): systemd-boot's own extra lines are off ("auto-entries no", "auto-firmware no"),
so the menu no longer shows "EFI Default Loader" (the firmware's fallback copy, \\EFI\\BOOT\\BOOTX64.EFI: on an office
desktop Windows' own copy) or "Reboot Into Firmware Interface". systemd-boot has no switch for its Windows line alone
("auto-entries" turns off Windows, the EFI shell and the fallback copy together), so Windows is our own line instead
(tc-ow-windows, the same Windows Boot Manager that systemd-boot's line started), written when the EFI partition holds
\\EFI\\Microsoft\\Boot\\bootmgfw.efi. systemd-boot leaves out a line whose program is not there.

P296 (owner, 18 December 2026: "agreed, add it to next update" and "agreed, add both to next update"): the menu that
Space opens is our own program (thinclient-menu), which looks at the PC first and shows only the lines that apply
(this replaces the lists of P265, P266 and the P274 update above, whose lines were systemd-boot's).
systemd-boot cannot start an entry on Space (only 1 to 9 and an entry's own key do that; Type #1 entries have none),
so Space shows systemd-boot's screen first, and it holds ONE line, which reads where the PC started from
("Started from: USB stick" on a stick, "Started from: this PC (installed thin client)" on the PC's own disk). Enter on
it starts the thin client's line; systemd-boot notes that its menu was shown (LoaderTimeMenuUSec), and the thin
client then opens our menu in that same start (thinclient-menu-generator). With no key the line starts the thin client
as before. While a new version or new boot files are on trial, their lines are there too (the same words; systemd-boot
adds the versions), as the way back. The tool lines (Check, Install, Make a new stick, Reset, Remove) are no longer
entries: our menu runs them in that same start (thinclient-install with the tool's mode), and starts Windows, Linux or
the thin client installed on the PC once through the firmware (BootNext). A desktop's Windows and Linux lines stay off
systemd-boot's screen too; they are written only when the admin's boot_menu.default is "other" (the PC starts Windows
by default, P249), which needs the line.

P313 (owner, 20 December 2026: "go, add it to this build"), the PC's own disk (an office desktop next to Windows or
Linux, or the stick's layout on the PC's disk, thin client only): every start shows the whole list on systemd-boot's
screen for the admin's wait (boot_menu.seconds, default 5), with no key needed:

  tc-z*-...           "Thin client (v1.13)"   the default, chosen when the wait ends (the trial lines, as above, first)
  tc-ow-windows       "Windows"               when \\EFI\\Microsoft\\Boot\\bootmgfw.efi is there (always written then)
  tc-o-<folder>       "Linux"                 one line for each other system's loader on the EFI partition
  tc-m1-reset         "Reset this thin client"   starts the thin client straight into the tool (tc_mode=reset)
  tc-m0-makestick     "Make a new stick"         the same, tc_mode=makestick

systemd-boot sorts these by id, highest first (z, then ow, then o-, then m1, then m0). The thin client's lines carry
tc_list=1: thinclient-menu-generator never opens our menu for them (the list itself holds the tools). With a wait of 0
the screen stays hidden and Space shows the same list. This replaces, for the PC's own disk, P296's one line
("Started from: this PC (installed thin client)", Enter opening our menu) and the 20 December line "Thin client menu";
a stick keeps P296's one line.

Written with AI assistance (Claude).
"""
import os
import re

SLOT_DIR = 'EFI/thinclient/slots'      # a stick: each slot's kernel and start-up image, copied from TC_A and TC_B
ENTRIES = 'loader/entries'
LOADER_CONF = 'loader/loader.conf'
MARK = '# thinclient-sdboot'           # the first line of each file we write: ours, and nothing else is touched
DEFAULT = 'tc-z*'
OTHER_DEFAULT = 'tc-o*'                # boot_menu.default "other": the first other system's line (Windows sorts first)
WINDOWS_ID = 'tc-ow-windows'           # P249: Windows, our own line (systemd-boot's own lines are off)
WINDOWS_LOADER = '/EFI/Microsoft/Boot/bootmgfw.efi'
ESP_ENTRIES = 'esp-entries'            # main(): the lines that go on the PC's EFI partition (the bundle's efi/esp-entries/)
NAME = re.compile(r'^tc-[a-z0-9]+(?:-[A-Za-z0-9]+)*$')
COUNTED = re.compile(r'^(?P<id>tc-[a-z0-9-]+?(?:-[AB])?)\+(?P<left>\d+)(?:-(?P<done>\d+))?\.conf$')
PLAIN = re.compile(r'^(?P<id>tc-[a-z0-9-]+?(?:-[AB])?)\.conf$')
TRIES = 2
# P296: the one line systemd-boot shows on Space (the agreed words, owner, 18 December 2026)
HEADING_STICK = 'Started from: USB stick'
HEADING_DISK = 'Started from: this PC (installed thin client)'
# 20 December 2026: the thin client's line on the start screen shown for a wait (next to another system), beside
# "Windows" or "Linux"; the hidden screen (a wait of 0, opened by Space) keeps HEADING_DISK (P296)
TITLE_SHOWN = 'Thin client'
# P313 (owner, 20 December 2026: "go, add it to this build"): the tools on the PC's own disk are lines of the list,
# after the other systems (systemd-boot sorts by id, highest first: tc-z*, tc-ow-windows, tc-o-*, tc-m1, tc-m0). They
# replace the 20 December line "Thin client menu" (tc-n-menu), which a refresh removes.
TITLE_RESET = 'Reset this thin client'
TITLE_MAKESTICK = 'Make a new stick'
RESET_ID = 'tc-m1-reset'
MAKESTICK_ID = 'tc-m0-makestick'
STICK_SECONDS = 3                      # P313: a stick's start screen (boot_menu.stick_seconds' default), tc_keywait=
LIST_MARK = 'tc_list=1'                # the thin client's lines on that list: never open our menu (thinclient-menu-generator)
# The name of the thin client's lines (owner, 15 December 2026: "its not <company> until its enrolled"): always this,
# whatever the image's brand or company. Replaces P206's brand name on the boot menus (10 December 2026).
BOOT_NAME = 'Thin Client'
# Keys a start adds to the command line; the rest is the version's own line (boot.tar's cmdline, or the running one).
OWN_KEYS = ('panic', 'live-media', 'live-media-path', 'tc_slot', 'tc_boot', 'tc_loader', 'tc_mode', 'tc_route',
            'tc_data', 'systemd.unit', 'vt.global_cursor_default', 'BOOT_IMAGE', 'initrd',
            'tc_esp',   # P274: GRUB's ID of the EFI partition it started from, never carried into another menu
            'tc_menu', 'tc_wait', 'tc_os',   # P296: our menu's marks, never carried into another line
            'tc_list', 'tc_keywait',         # P313: the list's mark, a stick's start screen
            'tc_check')                      # a tool line's image check (20 December 2026)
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


CASES = ('stick', 'disk')                                           # P265: a stick, or the stick layout on a PC's disk


def heading(case):
    """P296: the words of the one line systemd-boot shows on Space."""
    return HEADING_STICK if case == 'stick' else HEADING_DISK


def stick_entries(state, cmdline, name, versions=None, grub_fallback=False, case='stick', installed_here=True,
                  others=None, wait=0, shorts=None, keywait=STICK_SECONDS):
    """{entry id: (tries or 0, text)} for a stick. state is grubenv's (slot, trial, boot_trial); cmdline maps a slot to
    its version's own command line; versions maps a slot to its version. case (P265): 'stick' (a USB stick), or 'disk'
    (the stick's layout on the PC's own disk). P296: only the lines that start the thin client, each called by where
    the PC started from (heading); the tools are our own menu's (thinclient-menu). name,
    installed_here and others are kept for the callers from before P296 and not used.
    P313 (owner, 20 December 2026): case 'disk' is the PC's own disk: the thin client's lines read "Thin client (v1.13)"
    (shorts: a slot's short number) and carry tc_list=1 (and tc_wait= for a wait above 0), and the list ends with
    "Reset this thin client" and "Make a new stick" (disk_tools). P313 for sticks (owner, 20 December 2026: "go with
    B, add it to this build"): a stick's lines carry tc_keywait= (the admin's boot_menu.stick_seconds), and the thin
    client shows "Starting the thin client… Press Space for the start menu" for that long (thinclient-start-key);
    systemd-boot's screen is not used on a stick (loader_conf menu=False). The words stay P296's, for the log only."""
    versions = versions or {}
    shorts = shorts or {}
    good = state.get('slot') or 'A'
    trial = state.get('trial') or ''
    listed = case == 'disk'
    marks = list_marks(wait) if listed else f' tc_keywait={int(keywait)}'

    def run(slot, boot):
        files = f'/{SLOT_DIR}/{slot}'
        options = (f'{cmdline.get(slot, "")} panic=10 live-media=/dev/disk/by-label/TC_{slot} tc_slot={slot} '
                   f'tc_boot={boot} tc_loader=sdboot{marks}').strip()
        title = shown_title(shorts.get(slot, '')) if listed else heading(case)
        return _entry(title, versions.get(slot, ''), f'{files}/vmlinuz', f'{files}/initrd.img', options)

    out = {f'tc-z1-good-{good}': (0, run(good, 'current'))}
    if trial in ('A', 'B') and trial != good:
        out[f'tc-z2-trial-{trial}'] = (TRIES, run(trial, 'current'))
    if state.get('boot_trial'):   # no version: the good line beside it then shows its version, not the file name
        out[f'tc-z3-boot-{good}'] = (TRIES, run(good, 'next').replace(f'version {versions.get(good)}\n', '')
                                     if versions.get(good) else run(good, 'next'))
    if grub_fallback:
        out['tc-z0-grub'] = (0, _efi_entry(heading(case), '/EFI/thinclient/grub/grubx64.efi'))
    if listed:
        files = f'/{SLOT_DIR}/{good}'
        out.update(_tools(lambda mode: (f'{cmdline.get(good, "")} live-media=/dev/disk/by-label/TC_{good} '
                                        f'tc_mode={mode} tc_check={good} systemd.unit=thinclient-install.target '
                                        'vt.global_cursor_default=1').strip(), files))
    return out


def list_marks(wait):
    """P313: what the thin client's lines on the PC's own list carry: tc_list=1 (never our menu), and tc_wait= for a wait
    above 0 (an older version started from this list as the way back then does not open its menu either)."""
    return f' {LIST_MARK}' + (f' tc_wait={int(wait)}' if int(wait or 0) > 0 else '')


def _tools(options, files):
    """P313: "Reset this thin client" and "Make a new stick" on the PC's own list, each starting the good slot straight
    into the tool (tc_mode=, thinclient-install.target). No tc_slot: the slot helpers (thinclient-stick-boot, -good,
    -install, -update, -staged need it), the vault and the private network stay off, as the tool lines before P296.
    tc_check=<the good slot> instead (20 December 2026): the start-up image's check (0031-thinclient-verify) reads it
    when there is no tc_slot, so a tool starts only a checked image, as a normal start does (before P313 the tools ran
    in a checked start, from our menu). Nothing else reads tc_check. options(mode) is the line's command line; files
    its folder."""
    return {RESET_ID: (0, _entry(TITLE_RESET, '', f'{files}/vmlinuz', f'{files}/initrd.img', options('reset'))),
            MAKESTICK_ID: (0, _entry(TITLE_MAKESTICK, '', f'{files}/vmlinuz', f'{files}/initrd.img',
                                     options('makestick')))}


def desktop_entries(state, cmdline, name, data_uuid, versions=None, others=None, wait=0, shorts=None):
    """{entry id: (tries or 0, text)} for an office desktop: on TC_DATA (systemd-boot's XBOOTLDR partition), each
    slot a folder there (live/, live-b/), the system copied into memory (toram). P296: only the lines that start the
    thin client. wait: the admin's boot_menu.seconds (0: the screen stays hidden until Space). name and others are not
    used (kept for the callers). shorts (P296 follow-up, owner 20 December 2026): a slot's short number (v1.N).
    P313 (owner, 20 December 2026: "go, add it to this build"): the whole list at every start, whatever the wait: the
    thin client's lines read "Thin client (v1.13)" ("Thin client" when the number is not known) and carry tc_list=1
    (and tc_wait= for a wait above 0), and "Reset this thin client" and "Make a new stick" follow (the other systems'
    lines are on the EFI partition, other_entries). Replaces the hidden screen's "Started from: this PC (installed thin
    client)" and the line "Thin client menu" (20 December 2026)."""
    versions = versions or {}
    good = state.get('slot') or 'A'
    trial = state.get('trial') or ''
    folders = {'A': 'live', 'B': 'live-b'}
    shorts = shorts or {}
    marks = list_marks(wait)

    def run(slot, boot):
        folder = folders[slot]
        options = (f'{cmdline.get(slot, "")} toram panic=10 live-media=/dev/disk/by-uuid/{data_uuid} '
                   f'live-media-path=/{folder} tc_route=desktop tc_slot={slot} tc_data={data_uuid} tc_boot={boot} '
                   f'tc_loader=sdboot{marks}').strip()
        return _entry(shown_title(shorts.get(slot, '')), versions.get(slot, ''), f'/{folder}/vmlinuz',
                      f'/{folder}/initrd.img', options)

    out = {f'tc-z1-good-{good}': (0, run(good, 'current'))}
    if trial in ('A', 'B') and trial != good:
        out[f'tc-z2-trial-{trial}'] = (TRIES, run(trial, 'current'))
    if state.get('boot_trial'):   # no version: the good line beside it then shows its version, not the file name
        out[f'tc-z3-boot-{good}'] = (TRIES, run(good, 'next').replace(f'version {versions.get(good)}\n', '')
                                     if versions.get(good) else run(good, 'next'))
    folder = folders[good]
    out.update(_tools(lambda mode: (f'{cmdline.get(good, "")} toram live-media=/dev/disk/by-uuid/{data_uuid} '
                                    f'live-media-path=/{folder} tc_route=desktop tc_data={data_uuid} tc_mode={mode} '
                                    f'tc_check={good} systemd.unit=thinclient-install.target '
                                    'vt.global_cursor_default=1').strip(),
                      f'/{folder}'))
    return out


def shown_title(short):
    """The thin client's line on the PC's own list (P296 follow-up and P313, owner 20 December 2026): "Thin client
    (v1.11)"; "Thin client" when the number is not known."""
    return f'{TITLE_SHOWN} ({short})' if short else TITLE_SHOWN


def windows_entry():
    """Windows Boot Manager on the PC's EFI partition, as our own line (P249)."""
    return _efi_entry('Windows', WINDOWS_LOADER)


def _found(base, parts):
    """The path of base/parts... when it is there, letter case ignored (FAT ignores it; a test folder may not); else ''."""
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


def other_entries(esp):
    """{entry id: (0, text)}: Windows (P249: our own line, tc-ow-windows) and one line for each other system's loader in
    this EFI partition's \\EFI\\<name>\\ (shim, else grub, else systemd-boot), as the desktop's GRUB menu offered them.
    Loaders on other disks or partitions are not offered (systemd-boot starts only from its own). P266: such a line is
    called "Linux" (with its folder's name when there are several: "Linux (fedora)")."""
    out = {}
    windows = _found(esp, WINDOWS_LOADER.strip('/').split('/'))
    if windows and os.path.isfile(windows):
        out[WINDOWS_ID] = (0, windows_entry())
    root = os.path.join(esp, 'EFI')
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return out
    linux = []
    for folder in names:
        if folder.lower() in ('boot', 'microsoft', 'thinclient', 'thinclient-record', 'debian', 'linux', 'systemd'):
            continue
        for loader in ('shimx64.efi', 'grubx64.efi', 'systemd-bootx64.efi'):
            if os.path.isfile(os.path.join(root, folder, loader)):
                linux.append((folder, loader))
                break
    for folder, loader in linux:
        key = re.sub(r'[^a-z0-9]+', '', folder.lower())[:24] or 'other'
        title = 'Linux' if len(linux) == 1 else f'Linux ({folder})'
        out[f'tc-o-{key}'] = (0, _efi_entry(title, f'/EFI/{folder}/{loader}'))
    return out


def loader_conf(seconds=0, default=DEFAULT, menu=True):
    """systemd-boot's settings: the wait (0: the menu stays hidden until a key is held) and the default line. The
    editor is off, so the command line cannot be changed at the PC (no root shell from the menu); the random seed is
    not used. P249: systemd-boot's own lines are off (no "EFI Default Loader", no "Reboot Into Firmware Interface");
    Windows is our own line (other_entries). menu=False (P313, a stick): "timeout menu-disabled", no screen even when a
    key is held (the thin client's own start screen offers our menu, thinclient-start-key)."""
    seconds = int(seconds)
    wait = (seconds if seconds > 0 else 0) if menu else 'menu-disabled'
    lines = [MARK, f'timeout {wait}', f'default {default}', 'editor no',
             'auto-entries no', 'auto-firmware no', 'console-mode keep']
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

    A desktop's FOLDER also gets esp-entries/ (P249), for the PC's EFI partition (\\loader\\entries\\): since P313
    (owner, 20 December 2026) Windows' own line again (tc-ow-windows), so the list shows "Windows" from the very first
    start; systemd-boot leaves it out where the Boot Manager is not there (empty from P296 to P313).
    TC_MENU_SECONDS: the desktop's wait (the build's --menu-seconds).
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
        conf = loader_conf(0, menu=False)   # P313
    else:
        entries = desktop_entries(state, {'A': cmdline}, name, '@DATA_UUID@', {'A': version})
        conf = loader_conf(int(os.environ.get('TC_MENU_SECONDS', '0')))
        os.makedirs(os.path.join(folder, ESP_ENTRIES), exist_ok=True)   # the installers copy what is in it
        with open(os.path.join(folder, ESP_ENTRIES, f'{WINDOWS_ID}.conf'), 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(windows_entry())   # P313: on the list whenever Windows is there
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
