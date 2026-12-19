"""Desks next to Windows (P281 extension; owner, 20 December 2026: "keep windows, add desks next to windows to next
update ... add this in next build itself"; "shrink windows by 1 gb").

A PC with the thin client installed next to Windows (the office desktop option, its system on TC_DATA) runs desks as a
whole-disk PC does: their own disks on TC_DESKS (1 GB, made once in free space), their system a read-only copy of the
host's running system in the host's memory, never TC_DATA itself. Covered here: the mode decision, the PC's disk found
from tc_data=, the running slot's folder, the image's size and its commands, QEMU's line for the image in memory, the
memory share, the desk unit (the copy made outside its own mount namespace), the copy checked against the signed list
(with the commands faked), and the Windows installer's optional 1 GB (asked first; placeholder texts) and its removal.
Written with AI assistance (Claude Code)."""
import configparser
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
UNITS = RFS / 'etc/systemd/system'
WINDOWS = MODULE / 'windows'
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tchost  # noqa: E402
import tcsettings  # noqa: E402

GOOD = dict(line='boot=live toram tc_route=desktop tc_slot=B tc_data=1234-ABCD', own_disk='/dev/nvme0n1',
            internal=True, desktop=True, kvm=True, qemu=True, mem_mb=15800, floor_mb=8 * 1024 * 90 // 100, monitors=3,
            desks_part='', free_bytes=1100 * tchost.MIB, cores=8, connected=2)


def load_host():
    try:
        import pwd  # noqa: F401
    except ImportError:
        raise unittest.SkipTest('thinclient-host needs a Linux system')
    loader = importlib.machinery.SourceFileLoader('thinclient_host_windows', str(RFS / 'usr/local/sbin/thinclient-host'))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Decide(unittest.TestCase):
    cfg = tcsettings.DEFAULTS['host']

    def test_next_to_windows_is_a_host(self):
        mode, reason, _ = tchost.decide(self.cfg, GOOD)
        self.assertEqual(mode, tchost.HOST, reason)

    def test_still_needs_room_for_tc_desks(self):
        for free in (None, 200 * tchost.MIB):
            mode, reason, _ = tchost.decide(self.cfg, dict(GOOD, free_bytes=free))
            self.assertEqual(mode, tchost.NATIVE)
            self.assertIn('TC_DESKS', reason)
        self.assertEqual(tchost.decide(self.cfg, dict(GOOD, free_bytes=None, desks_part='/dev/nvme0n1p6'))[0],
                         tchost.HOST, 'TC_DESKS made before')

    def test_a_stick_still_never_hosts(self):
        self.assertEqual(tchost.decide(self.cfg, dict(GOOD, internal=False))[0], tchost.NATIVE)


class TheDisk(unittest.TestCase):
    def test_the_disk_that_holds_tc_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            sys_block = Path(tmp) / 'sys'
            (sys_block / 'nvme0n1' / 'nvme0n1p5').mkdir(parents=True)
            (sys_block / 'nvme0n1' / 'nvme0n1p5' / 'partition').write_text('5')
            os.symlink(sys_block / 'nvme0n1' / 'nvme0n1p5', sys_block / 'nvme0n1p5') if hasattr(os, 'symlink') and \
                sys.platform != 'win32' else self.skipTest('symlinks')
            by_uuid = Path(tmp) / 'by-uuid'
            by_uuid.mkdir()
            os.symlink('/dev/nvme0n1p5', by_uuid / '1234-ABCD')
            self.assertEqual(tchost.desktop_disk(GOOD['line'], str(by_uuid), str(sys_block)), '/dev/nvme0n1')
            self.assertEqual(tchost.desktop_disk('boot=live tc_route=desktop', str(by_uuid), str(sys_block)), '')
            self.assertEqual(tchost.desktop_disk('tc_data=../../etc', str(by_uuid), str(sys_block)), '')

    def test_the_running_slots_folder(self):
        self.assertEqual(tchost.desktop_slot_dir(GOOD['line'], '/d'), os.path.join('/d', 'live-b'))
        self.assertEqual(tchost.desktop_slot_dir('tc_slot=A', '/d'), os.path.join('/d', 'live'))
        self.assertEqual(tchost.desktop_slot_dir('boot=live', '/d'), '')


class TheImage(unittest.TestCase):
    def test_sizes(self):
        image, tmpfs = tchost.desk_system_mb(685637632, 12195776, 39951849)
        self.assertGreaterEqual(image * tchost.MIB, 685637632 * 1.02)
        self.assertLess(image, 760)
        self.assertGreater(tmpfs, image + 50)
        self.assertLessEqual(tmpfs, tchost.DESK_SYSTEM_RESERVE_MB, 'the memory taken off covers it')

    def test_commands(self):
        cmds = tchost.desk_system_commands('/run/x', 720, 800)
        self.assertEqual(cmds[0][:3], ['mount', '-t', 'tmpfs'])
        self.assertIn('size=800M,mode=0700,nodev,nosuid,noexec', cmds[0])
        self.assertEqual(cmds[1], ['truncate', '-s', '720M', os.path.join('/run/x', 'system.img')])
        self.assertIn('^has_journal', cmds[2])
        self.assertIn(tchost.DESK_SYSTEM_LABEL, cmds[2])
        self.assertEqual(tchost.desk_system_commands('/run/x', 720, 800, mounted=True)[0][0], 'truncate')

    def test_qemu_reads_the_image_in_memory_read_only(self):
        ids = tchost.desk_ids(b'x' * 32, 1)
        cmd = tchost.qemu_command(1, mem_mb=2048, cpus=2, slot_device='/run/thinclient/host/system/system.img',
                                  kernel='/k', initrd='/i', line='boot=live', disk='/d.img', ids=ids, gl=False,
                                  agent='/a', qmp='/q', audio=False, system_cache='writeback')
        drive = next(a for a in cmd if a.startswith('file=/run/thinclient/host/system/system.img'))
        self.assertIn('readonly=on', drive)
        self.assertIn('cache=writeback', drive)
        whole = tchost.qemu_command(1, mem_mb=2048, cpus=2, slot_device='/dev/sda3', kernel='/k', initrd='/i',
                                    line='boot=live', disk='/d.img', ids=ids, gl=False, agent='/a', qmp='/q', audio=False)
        self.assertIn('file=/dev/sda3,format=raw,if=none,id=system,readonly=on,cache=none', whole)

    def test_the_desk_line_keeps_no_toram_and_no_tc_data(self):
        line = tchost.desk_cmdline(GOOD['line'], 1, False)
        for word in ('toram', 'tc_route', 'tc_data', 'tc_slot'):
            self.assertNotIn(word, line)
        self.assertIn('live-media=/dev/vda', line)


class TheUnit(unittest.TestCase):
    def test_the_copy_is_made_outside_the_desks_own_namespace(self):
        text = (UNITS / 'thinclient-desk@.service').read_text(encoding='utf-8')
        parser = configparser.ConfigParser(strict=False, interpolation=None)
        parser.read_string(text)
        self.assertEqual(parser['Service']['ExecStartPre'], '+/usr/local/sbin/thinclient-host desk-system')
        self.assertIn('PrivateTmp=yes', text)
        self.assertEqual(parser['Service']['TimeoutStartSec'], '300')


class TheCopy(unittest.TestCase):
    """desk_system with the commands faked: the copy goes into live/ of the image, checked against the signed list;
    a mismatch stops it; a second call uses the copy made."""

    def setUp(self):
        self.host = load_host()
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir = self.tmp / 'run'
        self.data = self.tmp / 'data'
        slot = self.data / 'live-b'
        slot.mkdir(parents=True)
        self.system = b'squashfs' * 1000
        (slot / 'filesystem.squashfs').write_bytes(self.system)
        (slot / 'vmlinuz').write_bytes(b'kernel')
        (slot / 'initrd.img').write_bytes(b'initrd')
        self.listed = {'version': 'v9', 'files': {'filesystem.squashfs': {
            'size': len(self.system), 'sha256': hashlib.sha256(self.system).hexdigest()}}}
        (slot / 'latest.json').write_text(json.dumps(self.listed), encoding='utf-8')
        self.fill = self.run_dir / 'system-fill'
        self.calls = []

        def fake_run(cmd, check=False, quiet=False, data=None):
            self.calls.append(cmd)
            if cmd[0] == 'truncate':
                Path(cmd[-1]).write_bytes(b'')
            return mock.Mock(returncode=0, stdout='', stderr='')

        patches = [mock.patch.object(tchost, 'RUN', str(self.run_dir)),
                   mock.patch.object(tchost, 'DESK_SYSTEM_DIR', str(self.run_dir / 'system')),
                   mock.patch.object(tchost, 'DATA', str(self.data)),
                   mock.patch.object(tchost, 'cmdline', lambda: GOOD['line']),
                   mock.patch.object(tchost, 'desktop_slot_dir', lambda line, data=None: str(slot)),
                   mock.patch.object(self.host, 'run', fake_run),
                   mock.patch.object(self.host.tcown, 'mount_source', lambda folder: '')]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def test_copied_checked_and_marked_ready_once(self):
        folder = self.host.desk_system()
        self.assertEqual((self.fill / 'live' / 'filesystem.squashfs').read_bytes(), self.system)
        self.assertEqual((Path(folder) / 'vmlinuz').read_bytes(), b'kernel')
        ready = json.loads((Path(folder) / 'ready.json').read_text(encoding='utf-8'))
        self.assertEqual(ready['version'], 'v9')
        self.assertEqual(ready['from'], 'live-b')
        kinds = [c[0] for c in self.calls]
        self.assertEqual(kinds, ['mount', 'truncate', 'mke2fs', 'mount', 'umount'])
        self.calls.clear()
        self.host.desk_system()
        self.assertEqual(self.calls, [], 'made once per start')

    def test_a_copy_that_does_not_match_its_list_stops(self):
        self.listed['files']['filesystem.squashfs']['sha256'] = '0' * 64
        (self.data / 'live-b' / 'latest.json').write_text(json.dumps(self.listed), encoding='utf-8')
        with self.assertRaises(RuntimeError):
            self.host.desk_system()
        self.assertFalse((self.run_dir / 'system' / 'ready.json').exists())
        self.assertEqual(self.calls[-1][0], 'umount', 'the image is let go')

    def test_a_wrong_size_stops_before_anything_is_made(self):
        self.listed['files']['filesystem.squashfs']['size'] = 5
        (self.data / 'live-b' / 'latest.json').write_text(json.dumps(self.listed), encoding='utf-8')
        with self.assertRaises(RuntimeError):
            self.host.desk_system()
        self.assertEqual(self.calls, [])


class WindowsInstaller(unittest.TestCase):
    """The Windows installer's optional 1 GB for the desks (owner, 20 December 2026: "shrink windows by 1 gb"), asked
    before Windows is shrunk, with placeholder texts that are not agreed yet; the removal deletes TC_DESKS too."""

    def setUp(self):
        self.install = (WINDOWS / 'install-thinclient.ps1').read_text(encoding='utf-8')
        self.uninstall = (WINDOWS / 'uninstall-thinclient.ps1').read_text(encoding='utf-8')

    def test_placeholders_marked_not_agreed(self):
        for name in ('$desksAskText', '$desksNoRoomText'):
            line = next(l for l in self.install.splitlines() if l.startswith(name + ' ='))
            self.assertIn('PLACEHOLDER, not agreed', line)

    def test_asked_before_windows_is_shrunk(self):
        ask = self.install.index('function Ask-Desks')
        shrink = self.install.index('Resize-Partition -DriveLetter C -Size ($c.Size - [int64]$desksMB * 1MB)')
        self.assertLess(ask, shrink)
        self.assertIn('-Desks', self.install)
        self.assertIn("ValidateSet('Ask', 'Yes', 'No')", self.install)

    def test_the_space_is_left_free_after_tc_data_for_the_thin_client_to_use(self):
        self.assertIn('$desksMB = 1026', self.install)
        self.assertIn('desks_offset', self.install)
        self.assertNotIn('New-Partition -DiskNumber $c.DiskNumber -Offset $desksAt', self.install,
                         'the thin client makes TC_DESKS itself (its ext4); Windows only leaves the space')

    def test_the_removal_deletes_tc_desks_by_its_place_and_type(self):
        self.assertIn('desks_offset', self.uninstall)
        self.assertIn('{0fc63daf-8483-4772-8e79-3d69d8477de4}', self.uninstall)
        before_growing = self.uninstall.index("Say 'Growing C: back'")
        self.assertLess(self.uninstall.index('TC_DESKS'), before_growing)


if __name__ == '__main__':
    unittest.main()
