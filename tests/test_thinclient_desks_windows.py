"""No desks next to Windows (owner, 23 December 2026: "our focus changed now. we focus on windows app rather than TC
installed alongside windows. so its either a lone_TC or a windows client (WC)"; "ok" to dropping desks next to Windows
too; then "go"). Desks next to Windows were built on 20 to 22 December 2026 (P281 extension); their code is kept at the
tag archive/tc-next-to-windows-20261223.

A PC with the thin client next to Windows (the office desktop option) runs one desk directly: tchost.decide refuses the
host mode there, also on a PC that ran desks before (its TC_DESKS stays as it is: the room taken from Windows stays;
nothing is shown). The desks' system copied into memory is gone from the image, and so are the Windows installer's
desks question and the stick menu's "Set up desks on this PC" with its room made from TC_DATA. The Windows removal still
deletes a TC_DESKS an earlier version made, by its place and type, so C: grows back over it.
Written with AI assistance (Claude Code)."""
import configparser
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
UNITS = RFS / 'etc/systemd/system'
SBIN = RFS / 'usr/local/sbin'
WINDOWS = MODULE / 'windows'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tchost  # noqa: E402
import tcsettings  # noqa: E402

GOOD = dict(line='boot=live toram tc_route=desktop tc_slot=B tc_data=1234-ABCD', own_disk='/dev/nvme0n1',
            internal=True, desktop=True, kvm=True, qemu=True, mem_mb=15800, floor_mb=8 * 1024 * 90 // 100, monitors=3,
            desks_part='/dev/nvme0n1p6', free_bytes=1100 * tchost.MIB, cores=8, connected=2)


class Decide(unittest.TestCase):
    cfg = tcsettings.DEFAULTS['host']

    def test_next_to_windows_runs_one_desk_even_with_tc_desks_made_before(self):
        mode, reason, suggest = tchost.decide(self.cfg, GOOD)
        self.assertEqual(mode, tchost.NATIVE)
        self.assertIn('next to Windows: one desk', reason)
        self.assertFalse(suggest, 'nothing is shown')
        self.assertEqual(tchost.decide(self.cfg, dict(GOOD, own_disk='', desks_part=''))[0], tchost.NATIVE)

    def test_the_same_pc_alone_still_hosts(self):
        alone = dict(GOOD, line='boot=live tc_slot=B', desktop=False)
        self.assertEqual(tchost.decide(self.cfg, alone)[0], tchost.HOST)

    def test_a_desk_vm_is_still_a_desk(self):
        self.assertEqual(tchost.decide(self.cfg, dict(GOOD, line=GOOD['line'] + ' tc_desk=1'))[0], tchost.DESK)


class Removed(unittest.TestCase):
    def test_the_desks_system_in_memory_is_gone(self):
        for name in ('desktop_disk', 'desktop_slot_dir', 'desk_system_mb', 'desk_system_commands', 'DESK_SYSTEM_DIR',
                     'DESK_SYSTEM_RESERVE_MB'):
            self.assertFalse(hasattr(tchost, name), name)
        host = (SBIN / 'thinclient-host').read_text(encoding='utf-8')
        for gone in ('def desk_system', 'desk-system', 'system_ready', 'system_early', "'writeback'"):
            self.assertNotIn(gone, host)
        self.assertIn("disk = '' if desktop else tcown.own_disk()", host)
        cmd = tchost.qemu_command(1, mem_mb=2048, cpus=2, slot_device='/dev/sda3', kernel='/k', initrd='/i',
                                  line='boot=live', disk='/d', ids=tchost.desk_ids(b'x' * 32, 1), gl=False,
                                  agent='/a', qmp='/q', audio=False)
        self.assertIn('file=/dev/sda3,format=raw,if=none,id=system,readonly=on,cache=none', cmd)

    def test_the_desk_unit_starts_from_the_running_slot_only(self):
        text = (UNITS / 'thinclient-desk@.service').read_text(encoding='utf-8')
        parser = configparser.ConfigParser(strict=False, interpolation=None)
        parser.read_string(text)
        self.assertNotIn('ExecStartPre', parser['Service'])
        self.assertNotIn('Next to Windows', text)

    def test_the_stick_menu_has_no_desk_room(self):
        menu = (SBIN / 'thinclient-menu').read_text(encoding='utf-8')
        for gone in ('Set up desks on this PC', 'Making room for desks', 'Desks could not be set up', 'tcdeskroom',
                     'def do_desks', 'def room_wanted'):
            self.assertNotIn(gone, menu)
        self.assertFalse((LIB / 'tcdeskroom.py').exists())


class WindowsInstaller(unittest.TestCase):
    def setUp(self):
        self.install = (WINDOWS / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.uninstall = (WINDOWS / 'uninstall-thinclient.ps1').read_text(encoding='utf-8')

    def test_no_desks_question_and_no_room_for_them(self):
        for gone in ('Desks need', 'desksAskText', 'Ask-Desks', 'Shrink-ForDesks', 'Test-CanRunDesks', '-Desks',
                     '$SwapGB', 'desks_offset =', 'Add-Room'):
            self.assertNotIn(gone, self.install)
        self.assertIn('archive/tc-next-to-windows-20261223', self.install)

    def test_the_removal_still_deletes_tc_desks_by_its_place_and_type(self):
        # A PC that got the room from an earlier version: Remove gives it back to Windows.
        self.assertIn('desks_offset', self.uninstall)
        self.assertIn('{0fc63daf-8483-4772-8e79-3d69d8477de4}', self.uninstall)
        before_growing = self.uninstall.index("Say 'Growing C: back'")
        self.assertLess(self.uninstall.index('TC_DESKS'), before_growing)


if __name__ == '__main__':
    unittest.main()
