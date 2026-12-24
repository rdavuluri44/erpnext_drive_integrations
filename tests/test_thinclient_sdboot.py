"""P223 (owner, 12 December 2026: "do this", after the GRUB advisories of December 2026): a PC that starts the UEFI way
starts Debian's signed systemd-boot instead of GRUB. systemd-boot's menu is made from the state the stick keeps
(tcsdboot), its own boot counting gives the trial and the fall-back, and a stick or desktop on GRUB moves to it by an
update with GRUB kept as the way back until systemd-boot has started the PC once.

Written with AI assistance (Claude)."""
import importlib.machinery
import importlib.util
import contextlib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient/tcsdboot.py'
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_boot_files as boot_files  # noqa: E402
pe = boot_files.pe


def tcsdboot():
    loader = importlib.machinery.SourceFileLoader('tcsdboot', str(LIB))
    spec = importlib.util.spec_from_loader('tcsdboot', loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


SD = tcsdboot()
GRUB = pe(b'sbat,1,x\ngrub,5,Free,grub,2.12,x\n')
SDBOOT = pe(b'sbat,1,x\nsystemd-boot,1,The systemd Developers,systemd,257,x\n') + b'.sdmagic\0#### LoaderInfo: systemd-boot'


def picked(folder):
    """What systemd-boot 257 starts by default from a folder of entries (src/boot/boot.c): entries with no tries left
    sort last, entries without a sort key by name, highest first; the default is the first whose name matches the
    loader.conf glob ('tc-z*')."""
    names = [n for n in os.listdir(folder) if n.endswith('.conf')]

    def key(name):
        left = SD.tries_left(name)
        return (left == 0, [-ord(c) for c in name])
    for name in sorted(names, key=key):
        match = SD.COUNTED.match(name) or SD.PLAIN.match(name)
        if match and re.fullmatch(r'tc-z.*', match.group('id')):
            return name
    return None


def started(folder, name):
    """systemd-boot starting a counted entry: one try spent (the file renamed), as it does before the kernel runs."""
    match = SD.COUNTED.match(name)
    if not match:
        return name
    left, done = int(match.group('left')), int(match.group('done') or 0)
    new = f"{match.group('id')}+{max(left - 1, 0)}-{done + 1}.conf"
    os.rename(os.path.join(folder, name), os.path.join(folder, new))
    return new


def _sd_key(entry_id):
    """A sort key close to systemd-boot's strverscmp_improved for our ids: '-' sorts below any letter or digit, runs of
    digits compare as numbers."""
    out = []
    for part in re.findall(r'\d+|[A-Za-z]+|-', entry_id):
        out.append((0, 0, '') if part == '-' else (2, int(part), '') if part.isdigit() else (1, 0, part))
    return out


class Menu(unittest.TestCase):
    def test_a_stick_starts_its_good_slot_and_has_no_tool_lines(self):
        # P296 (owner, 18 December 2026): the tools are our own menu's lines (thinclient-menu), not systemd-boot's
        entries = SD.stick_entries({'slot': 'B'}, {'B': 'boot=live quiet'}, 'Unformat', {'B': 'v2'})
        self.assertEqual(sorted(entries), ['tc-z1-good-B'])
        tries, text = entries['tc-z1-good-B']
        self.assertEqual(tries, 0)
        self.assertIn('linux /EFI/thinclient/slots/B/vmlinuz', text)
        self.assertIn('options boot=live quiet panic=10 live-media=/dev/disk/by-label/TC_B tc_slot=B tc_boot=current '
                      'tc_loader=sdboot', text)
        self.assertIn('version v2', text)
        self.assertTrue(text.startswith(SD.MARK + '\n'), 'our mark on the first line')
        self.assertIn('title Started from: USB stick\n', text)

    def test_a_trial_and_a_boot_file_trial_are_counted(self):
        entries = SD.stick_entries({'slot': 'A', 'trial': 'B', 'boot_trial': '1'}, {}, 'Unformat')
        self.assertEqual(entries['tc-z2-trial-B'][0], 2)
        self.assertIn('tc_slot=B tc_boot=current', entries['tc-z2-trial-B'][1])
        self.assertEqual(entries['tc-z3-boot-A'][0], 2)
        self.assertIn('tc_slot=A tc_boot=next', entries['tc-z3-boot-A'][1])

    def test_a_desktop_reads_its_slots_from_tc_data(self):
        entries = SD.desktop_entries({'slot': 'A', 'trial': 'B'}, {}, 'Unformat', '1A2B-3C4D', {'B': 'v2'})
        text = entries['tc-z2-trial-B'][1]
        self.assertIn('linux /live-b/vmlinuz', text)
        self.assertIn('toram panic=10 live-media=/dev/disk/by-uuid/1A2B-3C4D live-media-path=/live-b tc_route=desktop '
                      'tc_slot=B tc_data=1A2B-3C4D tc_boot=current tc_loader=sdboot', text)
        # P313: the tools are lines of the PC's own list again, "Reset this thin client" and "Make a new stick"
        self.assertEqual(sorted(entries), ['tc-m0-makestick', 'tc-m1-reset', 'tc-z1-good-A', 'tc-z2-trial-B'])
        self.assertIn(' tc_list=1', text)

    def test_the_screen_shown_for_a_wait_names_the_short_number(self):
        # P296 follow-up (owner, 20 December 2026): "Thin client (v1.11)" beside "Windows"
        state = {'slot': 'A', 'trial': 'B'}
        entries = SD.desktop_entries(state, {}, 'x', '1A2B-3C4D', {'A': 'b-1', 'B': 'b-2'}, wait=5,
                                     shorts={'A': 'v1.11', 'B': 'v1.12 test'})
        self.assertIn('\ntitle Thin client (v1.11)\n', entries['tc-z1-good-A'][1])
        self.assertIn('\ntitle Thin client (v1.12 test)\n', entries['tc-z2-trial-B'][1])
        self.assertIn('\ntitle Thin client\n', SD.desktop_entries(state, {}, 'x', 'u', {}, wait=5)['tc-z1-good-A'][1])
        # P313: the same words with a wait of 0 (Space shows the same list)
        hidden = SD.desktop_entries(state, {}, 'x', 'u', {}, wait=0, shorts={'A': 'v1.11'})
        self.assertIn('\ntitle Thin client (v1.11)\n', hidden['tc-z1-good-A'][1])

    def test_the_pcs_own_list_has_the_tools_in_the_agreed_order(self):
        # P313 (owner, 20 December 2026: "go, add it to this build"): Thin client (v1.N), Windows, Linux, Reset this thin
        # client, Make a new stick; no "Thin client menu" (tc-n-menu) any more
        import fnmatch
        state = {'slot': 'B'}
        for wait in (5, 0):
            entries = SD.desktop_entries(state, {'B': 'boot=live quiet'}, 'x', '1A2B-3C4D', {'B': 'b-2'}, wait=wait,
                                         shorts={'B': 'v1.13'})
            self.assertNotIn('tc-n-menu', entries)
            reset, stick = entries[SD.RESET_ID], entries[SD.MAKESTICK_ID]
            for (tries, text), mode, title in ((reset, 'reset', SD.TITLE_RESET), (stick, 'makestick', SD.TITLE_MAKESTICK)):
                self.assertEqual(tries, 0)
                self.assertIn(f'\ntitle {title}\n', text)
                self.assertNotIn('\nversion ', text)
                self.assertIn('linux /live-b/vmlinuz', text)
                self.assertIn('options boot=live quiet toram live-media=/dev/disk/by-uuid/1A2B-3C4D live-media-path=/live-b '
                              f'tc_route=desktop tc_data=1A2B-3C4D tc_mode={mode} tc_check=B '
                              'systemd.unit=thinclient-install.target '
                              'vt.global_cursor_default=1\n', text)
                self.assertNotIn('tc_slot', text, 'a tool starts no slot helpers, vault or private network')
            good = entries['tc-z1-good-B'][1]
            self.assertIn('\ntitle Thin client (v1.13)\n', good)
            self.assertIn('tc_loader=sdboot tc_list=1' + (' tc_wait=5' if wait else '') + '\n', good)
        self.assertEqual((SD.TITLE_RESET, SD.TITLE_MAKESTICK), ('Reset this thin client', 'Make a new stick'))
        # systemd-boot's order (by id, highest first), as the owner's list reads
        ids = ['tc-z1-good-B', SD.WINDOWS_ID, 'tc-o-fedora', SD.RESET_ID, SD.MAKESTICK_ID]
        self.assertEqual(sorted(ids, key=_sd_key, reverse=True), ids)
        for entry_id in (SD.RESET_ID, SD.MAKESTICK_ID):
            self.assertTrue(SD.NAME.match(entry_id))
            self.assertFalse(fnmatch.fnmatch(entry_id, SD.DEFAULT))
            self.assertFalse(fnmatch.fnmatch(entry_id, SD.OTHER_DEFAULT))
        self.assertIn('tc_list', SD.OWN_KEYS)
        self.assertEqual(SD.base_cmdline('boot=live tc_list=1 quiet'), 'boot=live quiet')

    def test_the_stick_layout_on_the_pcs_disk_has_the_same_list(self):
        # P313: the PC's own disk with the thin client only; a stick keeps P296's one line
        state = {'slot': 'A', 'trial': 'B'}
        entries = SD.stick_entries(state, {'A': 'boot=live', 'B': 'boot=live'}, 'x', {'A': 'b-1', 'B': 'b-2'},
                                   case='disk', wait=5, shorts={'A': 'v1.12', 'B': 'v1.13'})
        self.assertEqual(sorted(entries), ['tc-m0-makestick', 'tc-m1-reset', 'tc-z1-good-A', 'tc-z2-trial-B'])
        self.assertIn('\ntitle Thin client (v1.13)\n', entries['tc-z2-trial-B'][1])
        self.assertEqual(entries['tc-z2-trial-B'][0], SD.TRIES, 'the trial is still counted')
        self.assertIn('\ntitle Thin client (v1.12)\n', entries['tc-z1-good-A'][1])
        self.assertIn('tc_slot=A tc_boot=current tc_loader=sdboot tc_list=1 tc_wait=5\n', entries['tc-z1-good-A'][1])
        reset = entries[SD.RESET_ID][1]
        self.assertIn('linux /EFI/thinclient/slots/A/vmlinuz', reset)
        self.assertIn('options boot=live live-media=/dev/disk/by-label/TC_A tc_mode=reset tc_check=A '
                      'systemd.unit=thinclient-install.target vt.global_cursor_default=1\n', reset)
        self.assertIn('tc_mode=makestick ', entries[SD.MAKESTICK_ID][1])
        zero = SD.stick_entries({'slot': 'A'}, {}, 'x', case='disk', wait=0)
        self.assertIn('\ntitle Thin client\n', zero['tc-z1-good-A'][1])
        self.assertIn('tc_list=1', zero['tc-z1-good-A'][1])
        self.assertNotIn('tc_wait', zero['tc-z1-good-A'][1])
        stick = SD.stick_entries(state, {}, 'x', case='stick', wait=5, shorts={'A': 'v1.12'})
        self.assertEqual(sorted(stick), ['tc-z1-good-A', 'tc-z2-trial-B'], 'a stick is not changed')
        self.assertIn('title Started from: USB stick\n', stick['tc-z1-good-A'][1])
        self.assertNotIn('tc_list', stick['tc-z1-good-A'][1])

    def test_every_line_that_starts_our_system_is_checked_and_no_tool_line_starts_a_slot(self):
        # 20 December 2026: since P313 the tools are lines of the list; each starts the good slot without tc_slot (the
        # slot helpers, the vault and the private network stay off) but with tc_check=, which the start-up image's
        # check reads, so no line of ours starts an unchecked image
        states = ({'slot': 'A'}, {'slot': 'B', 'trial': 'A', 'boot_trial': 'next'})
        lists = []
        for state in states:
            for case in ('stick', 'disk'):
                lists.append(SD.stick_entries(state, {'A': 'boot=live', 'B': 'boot=live'}, 'x', {'A': 'a', 'B': 'b'},
                                              case=case, wait=5))
            lists.append(SD.desktop_entries(state, {'A': 'boot=live', 'B': 'boot=live'}, 'x', '1A2B-3C4D',
                                            {'A': 'a', 'B': 'b'}, wait=5))
        tools = 0
        for entries in lists:
            for entry_id, (_, text) in entries.items():
                options = next((line for line in text.splitlines() if line.startswith('options ')), None)
                if options is None:
                    continue   # another loader (GRUB as the way back), not our system
                words = dict(w.split('=', 1) for w in options.split()[1:] if '=' in w)
                with self.subTest(entry=entry_id):
                    self.assertTrue(words.get('tc_slot') in ('A', 'B') or words.get('tc_check') in ('A', 'B'),
                                    options)
                    if 'tc_mode' in words:
                        tools += 1
                        self.assertNotIn('tc_slot', words, 'a tool line starts no slot helpers, vault or network')
                        good = next(k for k in entries if k.startswith('tc-z1-good-'))[-1]
                        self.assertEqual(words['tc_check'], good, 'the tool checks the image it starts')
                    else:
                        self.assertNotIn('tc_check', words)
        self.assertEqual(tools, 8)
        self.assertIn('tc_check', SD.OWN_KEYS)
        self.assertEqual(SD.base_cmdline('boot=live tc_check=A quiet'), 'boot=live quiet')

    def test_every_grub_line_that_starts_our_system_is_checked_and_no_tool_line_starts_a_slot(self):
        # the BIOS list's "Reset this thin client" and "Make a new stick"; the desktop GRUB menu's two "Remove" lines
        # and (P313, its screen shown for a wait) "Reset this thin client" and "Make a new stick"
        for name, want in (('stick-grub.cfg', 2), ('desktop-grub.cfg', 4)):
            text = (MODULE / 'templates' / name).read_text(encoding='utf-8')
            tools = 0
            for line in text.splitlines():
                if not re.search(r'^\s*if linux /\S*vmlinuz ', line):
                    continue
                with self.subTest(template=name, line=line.strip()[:80]):
                    words = dict(w.split('=', 1) for w in line.split() if '=' in w)
                    self.assertTrue('tc_slot' in words or 'tc_check' in words, line)
                    if 'tc_mode' in words:
                        tools += 1
                        self.assertNotIn('tc_slot', words)
                        self.assertIn(words['tc_check'], ('$slot', '$tccheck'))
            self.assertEqual(tools, want, name)

    def test_the_editor_is_off_and_the_default_is_ours(self):
        conf = SD.loader_conf(0)
        self.assertIn('\ntimeout 0\n', conf)
        self.assertIn('\ndefault tc-z*\n', conf)
        self.assertIn('\neditor no\n', conf, 'nobody changes the command line at the PC')
        self.assertIn('\ntimeout 7\n', SD.loader_conf(7))
        self.assertIn('\ndefault tc-o*\n', SD.loader_conf(5, SD.OTHER_DEFAULT))

    def test_systemd_boots_own_lines_are_off(self):
        # P249 (owner, 14 December 2026): no "EFI Default Loader", no "Reboot Into Firmware Interface". systemd-boot
        # 257 has one switch for its Windows, EFI shell and fallback-copy lines together (auto-entries): all off.
        for conf in (SD.loader_conf(0), SD.loader_conf(9, SD.OTHER_DEFAULT)):
            self.assertIn('\nauto-entries no\n', conf)
            self.assertIn('\nauto-firmware no\n', conf)
            self.assertNotIn(' yes', conf.replace('editor no', ''))

    def test_the_versions_own_command_line_loses_what_a_start_adds(self):
        line = 'BOOT_IMAGE=/vmlinuz boot=live toram tc_slot=A tc_boot=next tc_loader=grub-efi panic=10 quiet splash'
        self.assertEqual(SD.base_cmdline(line), 'boot=live quiet splash')

    def test_systemd_boot_is_told_apart_from_grub(self):
        self.assertTrue(SD.is_sdboot(SDBOOT))
        self.assertFalse(SD.is_sdboot(GRUB))
        self.assertFalse(SD.is_sdboot(b''))

    def test_other_systems_on_the_efi_partition_get_a_line_windows_too(self):
        esp = Path(tempfile.mkdtemp())
        for folder, loader in (('Microsoft/Boot', 'bootmgfw.efi'), ('ubuntu', 'shimx64.efi'), ('fedora', 'grubx64.efi'),
                               ('thinclient', 'shimx64.efi'), ('empty', 'readme.txt'), ('BOOT', 'BOOTX64.EFI')):
            (esp / 'EFI' / folder).mkdir(parents=True)
            (esp / 'EFI' / folder / loader).write_bytes(b'x')
        others = SD.other_entries(str(esp))
        self.assertEqual(sorted(others), ['tc-o-fedora', 'tc-o-ubuntu', 'tc-ow-windows'], 'never the fallback copy')
        self.assertIn('efi /EFI/ubuntu/shimx64.efi', others['tc-o-ubuntu'][1])
        # P249: Windows is our own line now (systemd-boot's own lines are off), the Boot Manager it started before
        self.assertEqual(others['tc-ow-windows'][1],
                         '# thinclient-sdboot\ntitle Windows\nefi /EFI/Microsoft/Boot/bootmgfw.efi\n')

    def test_windows_is_found_whatever_the_letter_case_and_only_when_it_is_there(self):
        esp = Path(tempfile.mkdtemp())
        self.assertEqual(SD.other_entries(str(esp)), {})
        (esp / 'efi' / 'MICROSOFT' / 'boot').mkdir(parents=True)
        self.assertNotIn(SD.WINDOWS_ID, SD.other_entries(str(esp)), 'the folder without the Boot Manager')
        (esp / 'efi' / 'MICROSOFT' / 'boot' / 'BOOTMGFW.EFI').write_bytes(b'x')
        self.assertIn(SD.WINDOWS_ID, SD.other_entries(str(esp)))

    def test_with_the_other_system_as_default_windows_is_picked_first(self):
        # systemd-boot sorts lines without a sort key by name, highest first; "default tc-o*" picks the first match
        names = ['tc-z1-good-A', 'tc-o-ubuntu', 'tc-o-fedora', SD.WINDOWS_ID, 'tc-m0-makestick']   # an old tool line
        order = sorted(names, key=lambda n: [-ord(c) for c in n])
        self.assertEqual(order[0], 'tc-z1-good-A', 'the thin client stays first in the list')
        self.assertEqual(next(n for n in order if re.fullmatch(SD.OTHER_DEFAULT.replace('*', '.*'), n)), SD.WINDOWS_ID)
        self.assertLess(order.index('tc-o-fedora'), order.index('tc-m0-makestick'))


class Counting(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())

    def write(self, wanted):
        for action, name, text in SD.plan(str(self.folder), wanted):
            if action == 'write':
                (self.folder / name).write_text(text, encoding='utf-8', newline='\n')
        for action, name, _ in SD.plan(str(self.folder), wanted):
            if action == 'remove':
                (self.folder / name).unlink()

    def test_a_trial_that_starts_is_picked_and_one_that_never_starts_falls_back_to_the_good_slot(self):
        self.write(SD.stick_entries({'slot': 'A', 'trial': 'B'}, {}, 'Unformat'))
        self.assertEqual(picked(self.folder), 'tc-z2-trial-B+2-0.conf')
        started(self.folder, 'tc-z2-trial-B+2-0.conf')
        self.assertEqual(picked(self.folder), 'tc-z2-trial-B+1-1.conf', 'a second try')
        started(self.folder, 'tc-z2-trial-B+1-1.conf')
        self.assertEqual(picked(self.folder), 'tc-z1-good-A.conf', 'no tries left: the good slot again')
        self.assertTrue(SD.bad(str(self.folder), 'tc-z2-trial-B'))

    def test_writing_the_same_state_again_keeps_systemd_boots_count(self):
        wanted = SD.stick_entries({'slot': 'A', 'trial': 'B'}, {}, 'Unformat')
        self.write(wanted)
        started(self.folder, 'tc-z2-trial-B+2-0.conf')
        self.assertEqual(SD.plan(str(self.folder), wanted), [], 'nothing to do: the count is systemd-boot\'s')
        started(self.folder, 'tc-z2-trial-B+1-1.conf')
        self.write(wanted)
        self.assertTrue((self.folder / 'tc-z2-trial-B+0-2.conf').is_file(), 'a spent trial is not started again')

    def test_a_good_start_leaves_one_plain_line_and_only_our_files_are_touched(self):
        self.write(SD.stick_entries({'slot': 'A', 'trial': 'B'}, {}, 'Unformat'))
        (self.folder / 'auto-other.conf').write_text('title someone else\n', encoding='utf-8')
        self.write(SD.stick_entries({'slot': 'B'}, {}, 'Unformat'))
        names = sorted(os.listdir(self.folder))
        self.assertEqual(names, ['auto-other.conf', 'tc-z1-good-B.conf'])
        self.assertEqual(SD.bless(str(self.folder), 'tc-z1-good-B'), None, 'nothing counted left')

    def test_the_build_writes_a_new_sticks_menu(self):
        line = self.folder / 'cmdline'
        line.write_text('boot=live quiet tc_slot=A\n', encoding='utf-8')
        out = self.folder / 'efi'
        self.assertEqual(SD.main(['tcsdboot.py', 'stick', str(out), 'v9', 'Unformat', str(line)]), 0)
        self.assertEqual(sorted(os.listdir(out / 'loader/entries')),
                         ['tc-z1-good-A.conf'], 'a stick: P296\'s one line (P313 does not change sticks)')
        self.assertIn('timeout menu-disabled', (out / 'loader/loader.conf').read_text(encoding='utf-8'), 'P313')
        self.assertEqual(SD.main(['tcsdboot.py', 'desktop', str(out / 'd0'), 'v9', 'Unformat', str(line)]), 0)
        self.assertIn('\ntimeout 0\n', (out / 'd0/loader/loader.conf').read_text(encoding='utf-8'), 'no TC_MENU_SECONDS')
        # P313: the list shows "Windows" from the very first start: the bundle carries Windows' own line for the EFI
        # partition (systemd-boot leaves it out where Windows is not there); the tools are on TC_DATA's list
        self.assertEqual(os.listdir(out / 'd0/esp-entries'), ['tc-ow-windows.conf'])
        self.assertEqual((out / 'd0/esp-entries/tc-ow-windows.conf').read_text(encoding='utf-8'), SD.windows_entry())
        self.assertEqual(sorted(os.listdir(out / 'd0/loader/entries')),
                         ['tc-m0-makestick.conf', 'tc-m1-reset.conf', 'tc-z1-good-A.conf'])
        self.assertFalse((out / 'loader/esp-entries').exists() or (out / 'esp-entries').exists(), 'a stick has none')
        os.environ['TC_MENU_SECONDS'] = '9'
        self.addCleanup(os.environ.pop, 'TC_MENU_SECONDS', None)
        self.assertEqual(SD.main(['tcsdboot.py', 'desktop', str(out / 'd'), 'v9', 'Unformat', str(line)]), 0)
        self.assertIn('@DATA_UUID@', (out / 'd/loader/entries/tc-z1-good-A.conf').read_text(encoding='utf-8'))
        self.assertIn('timeout 9', (out / 'd/loader/loader.conf').read_text(encoding='utf-8'))


class StickMove(unittest.TestCase):
    """A stick that starts GRUB gets an update whose boot files carry systemd-boot (P222's stick, its tests' set-up)."""
    put = boot_files.StickBootFiles.put
    env = boot_files.StickBootFiles.env
    start = boot_files.StickBootFiles.start

    def setUp(self):
        boot_files.StickBootFiles.setUp(self)
        # As on a real stick: a partition mounted read-write cannot be mounted read-only a second time (mount exits
        # 32), and boot_esp() holds TC_EFI read-write, where the stick's boot state is (found on the test VM's BIOS
        # start, 12 December 2026).
        held = {}

        @contextlib.contextmanager
        def mounted(label, rw=True):
            if label in held and held[label] != rw:
                raise subprocess.CalledProcessError(32, ['mount', label])
            outer = label in held
            held[label] = rw
            try:
                yield str(self.parts[label])
            finally:
                if not outer:
                    held.pop(label, None)

        @contextlib.contextmanager
        def boot_esp():
            with mounted('TC_EFI') as folder:
                yield folder, 'stick'
        # P265: the stick's "Remove the thin client from this PC" line follows the PC's firmware entries; never this
        # machine's own in a test.
        installed = lambda: True  # noqa: E731
        # P313: a stick (on a build machine the disk check would see this machine's fixed disk: the PC's own list)
        case = lambda: 'stick'  # noqa: E731
        for name, fake in (('mounted', mounted), ('boot_esp', boot_esp), ('installed_here', installed),
                           ('boot_case', case)):
            patch = mock.patch.object(self.mod, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        for slot, version in (('TC_A', 'v2'), ('TC_B', '')):
            (self.parts[slot] / 'vmlinuz').write_bytes(b'kernel ' + slot.encode())
            (self.parts[slot] / 'initrd.img').write_bytes(b'initrd ' + slot.encode())
            (self.parts[slot] / 'version').write_text(version + '\n', encoding='utf-8')
        self.entries = self.efi / 'loader/entries'

    def cmdline(self, boot, loader):
        self.cmd.write_text(f'boot=live quiet tc_slot=A tc_boot={boot} tc_loader={loader}\n', encoding='utf-8')

    def moved(self):
        """The update and the start from its boot files (through GRUB, as this stick starts now), then the good mark."""
        self.put(grub=SDBOOT, extra={'cmdline': b'boot=live quiet\n', 'name': b'Unformat\n'})
        self.assertEqual(self.mod.boot(), 0)
        self.start('next')
        self.cmdline('next', 'grub-efi')
        self.assertEqual(self.mod.good(), 0)

    def test_the_menu_is_written_before_systemd_boot_goes_in_and_grub_is_kept(self):
        self.moved()
        self.assertEqual((self.efi / 'EFI/BOOT/grubx64.efi').read_bytes(), SDBOOT, 'systemd-boot is shim\'s second stage')
        self.assertEqual((self.efi / 'EFI/thinclient/grub/grubx64.efi').read_bytes(), GRUB, 'GRUB kept as the way back')
        self.assertEqual(self.env().get('sdboot'), 'trial')
        self.assertEqual(sorted(os.listdir(self.entries)),
                         ['tc-z0-grub.conf', 'tc-z1-good-A+2-0.conf'])
        self.assertIn('efi /EFI/thinclient/grub/grubx64.efi', (self.entries / 'tc-z0-grub.conf').read_text())
        self.assertEqual((self.efi / 'EFI/thinclient/slots/A/vmlinuz').read_bytes(), b'kernel TC_A')
        self.assertIn('default tc-z*', (self.efi / 'loader/loader.conf').read_text())
        good = (self.entries / 'tc-z1-good-A+2-0.conf').read_text()
        self.assertIn('options boot=live quiet panic=10 live-media=/dev/disk/by-label/TC_A', good)
        self.assertEqual(picked(self.entries), 'tc-z1-good-A+2-0.conf')

    def test_when_systemd_boot_never_starts_the_pc_grub_is_picked_after_two_tries(self):
        self.moved()
        name = started(self.entries, picked(self.entries))
        started(self.entries, name)
        self.assertEqual(picked(self.entries), 'tc-z0-grub.conf')

    def test_a_start_through_systemd_boot_finishes_the_move(self):
        self.moved()
        started(self.entries, picked(self.entries))
        self.cmdline('current', 'sdboot')
        self.assertEqual(self.mod.good(), 0)
        self.assertEqual(self.env().get('sdboot'), 'on')
        self.assertFalse((self.efi / 'EFI/thinclient/grub/grubx64.efi').exists(), 'GRUB\'s copy goes')
        self.assertEqual(sorted(os.listdir(self.entries)),
                         ['tc-z1-good-A.conf'])

    def test_a_start_through_grub_puts_grub_back_and_it_stays(self):
        self.moved()
        self.cmdline('current', 'grub-efi')
        self.assertEqual(self.mod.good(), 0)
        self.assertEqual(self.env().get('sdboot'), 'failed')
        self.assertEqual((self.efi / 'EFI/BOOT/grubx64.efi').read_bytes(), GRUB, 'GRUB is shim\'s second stage again')
        self.assertEqual(os.listdir(self.entries), [])
        self.assertFalse((self.efi / 'loader/loader.conf').exists())
        self.assertFalse((self.efi / 'EFI/thinclient/slots').exists())
        # the next update's systemd-boot does not try again on this PC
        self.put('v3', grub=SDBOOT)
        self.assertEqual(self.mod.boot(), 0)
        self.start('next')
        self.cmdline('next', 'grub-efi')
        self.assertEqual(self.mod.good(), 0)
        self.assertEqual((self.efi / 'EFI/BOOT/grubx64.efi').read_bytes(), GRUB)

    def test_an_older_set_with_grub_never_replaces_systemd_boot(self):
        self.moved()
        started(self.entries, picked(self.entries))
        self.cmdline('current', 'sdboot')
        self.mod.good()
        self.put('v3', grub=GRUB)
        self.assertEqual(self.mod.boot(), 0)
        self.cmdline('next', 'sdboot')
        self.mod.good()
        self.assertEqual((self.efi / 'EFI/BOOT/grubx64.efi').read_bytes(), SDBOOT)

    def test_a_slot_trial_gets_its_counted_line_and_a_spent_one_falls_back(self):
        self.moved()
        started(self.entries, picked(self.entries))
        self.cmdline('current', 'sdboot')
        self.mod.good()
        state = self.env()
        state.update(trial='B', tries='2', version_b='v3')
        self.mod.write_state(str(self.state), state)
        (self.parts['TC_B'] / 'version').write_text('v3\n', encoding='utf-8')
        self.assertEqual(self.mod.sd_sync(), 0)
        self.assertEqual(picked(self.entries), 'tc-z2-trial-B+2-0.conf')
        self.assertEqual((self.efi / 'EFI/thinclient/slots/B/vmlinuz').read_bytes(), b'kernel TC_B')
        started(self.entries, started(self.entries, 'tc-z2-trial-B+2-0.conf'))
        self.assertEqual(picked(self.entries), 'tc-z1-good-A.conf')
        self.cmdline('current', 'sdboot')
        self.mod.good()   # the good slot started: the trial is over, its line and its files go
        self.assertEqual(sorted(os.listdir(self.entries)),
                         ['tc-z1-good-A.conf'])
        self.assertFalse((self.efi / 'EFI/thinclient/slots/B').exists())

    def test_a_boot_file_trial_whose_line_ran_out_is_over(self):
        self.moved()
        started(self.entries, picked(self.entries))
        self.cmdline('current', 'sdboot')
        self.mod.good()
        self.put('v3', grub=SDBOOT)
        self.assertEqual(self.mod.boot(), 0)
        self.assertTrue(self.env().get('boot_trial'))
        self.assertEqual(picked(self.entries), 'tc-z3-boot-A+2-0.conf')
        started(self.entries, started(self.entries, 'tc-z3-boot-A+2-0.conf'))
        self.cmdline('current', 'sdboot')
        self.mod.good()
        self.assertFalse(self.env().get('boot_trial'), 'those boot files failed here')
        self.assertFalse((self.efi / 'EFI/thinclient/boot/current/version').read_text().startswith('v3'))

    def test_a_pc_started_by_systemd_boot_with_no_sdboot_value_still_gets_its_trial_line(self):
        # 15 December 2026, the test VM: a boot state with no sdboot value on a PC systemd-boot started; the update's
        # trial went into grubenv only and the PC kept starting the version before.
        self.moved()
        started(self.entries, picked(self.entries))
        self.cmdline('current', 'sdboot')
        self.mod.good()
        state = self.env()
        state.update(sdboot='', trial='B', tries='2', version_b='v3')
        self.mod.write_state(str(self.state), state)
        (self.parts['TC_B'] / 'version').write_text('v3\n', encoding='utf-8')
        self.assertEqual(self.mod.sd_sync(), 0)
        self.assertEqual(self.env().get('sdboot'), 'on', 'noted, so the next calls need no guess')
        self.assertEqual(picked(self.entries), 'tc-z2-trial-B+2-0.conf')

    def test_failed_or_unsupported_is_never_overridden_by_the_command_line(self):
        self.moved()
        started(self.entries, picked(self.entries))
        self.cmdline('current', 'sdboot')
        self.mod.good()
        before = sorted(os.listdir(self.entries))
        for value in ('failed', 'unsupported'):
            state = self.env()
            state.update(sdboot=value, trial='B', tries='2', version_b='v3')
            self.mod.write_state(str(self.state), state)
            self.assertEqual(self.mod.sd_sync(), 0)
            self.assertEqual(self.env().get('sdboot'), value)
            self.assertEqual(sorted(os.listdir(self.entries)), before, 'no trial line written')

    def test_nothing_is_written_on_a_stick_that_does_not_use_systemd_boot(self):
        self.cmdline('current', 'grub-efi')
        self.assertEqual(self.mod.sd_sync(), 0)
        self.assertFalse(self.entries.exists())


class Build(unittest.TestCase):
    def read(self, rel):
        return (MODULE / rel).read_text(encoding='utf-8')

    def test_the_stick_and_the_bundle_carry_systemd_boot_as_shims_second_stage(self):
        stick = self.read('build_stick.sh')
        self.assertIn('systemd-bootx64.efi.signed', stick)
        self.assertIn('sdboot=on', stick)
        self.assertIn('systemd-boot-efi-amd64-signed', self.read('stick_in_container.sh'))
        self.assertIn('systemd-bootx64.efi.signed', self.read('build_desktop.sh'))

    def test_bios_pcs_keep_grub(self):
        self.assertIn('tc_loader=grub-$grub_platform', self.read('templates/stick-grub.cfg'))
        self.assertIn('i386-pc', self.read('build_stick.sh'))

    def test_the_installers_make_tc_data_systemd_boots_xbootldr_partition(self):
        linux = self.read('linux/install-thinclient.sh')
        self.assertIn('mkfs.vfat -F 32 -n TC_DATA', linux)
        self.assertIn(':ea00"', linux)
        self.assertIn('loader/loader.conf', linux)
        self.assertIn('tc-z0-grub.conf', linux, 'a GRUB setup moves with GRUB as the way back')
        windows = self.read('windows/install-thinclient.ps1')
        self.assertIn('{bc13c2ff-59e6-4262-a352-b275fd6f7172}', windows)
        self.assertIn('Set-TcDataType $upgrade $xbootldrType', windows)
        self.assertIn('tc-z0-grub.conf', windows)
        for remover in ('linux/uninstall-thinclient.sh', 'windows/uninstall-thinclient.ps1'):
            self.assertIn('thinclient-sdboot', self.read(remover), remover + ' removes only our systemd-boot files')


if __name__ == '__main__':
    unittest.main()
