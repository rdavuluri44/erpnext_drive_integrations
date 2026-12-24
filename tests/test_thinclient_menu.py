"""The start menu (P296; owner, 18 December 2026: "agreed, add both to next update", the texts agreed the same day):
Space while the PC starts shows ONE line saying where the PC started from; Enter opens our own menu (thinclient-menu)
in that same start, with only the lines that apply; the tools run there; "Update the installed thin client from this
stick" writes the stick's version into the installed thin client, which takes it at its next start.

Written with AI assistance (Claude Code)."""
import contextlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
SBIN = MODULE / 'rootfs/usr/local/sbin'
LIB = MODULE / 'rootfs/usr/local/lib/thinclient'
UNITS = MODULE / 'rootfs/etc/systemd/system'
GENERATOR = MODULE / 'rootfs/usr/lib/systemd/system-generators/thinclient-menu-generator'
sys.path.insert(0, str(LIB))
import tcothers  # noqa: E402
import tcshort  # noqa: E402

WIN = 'aaaaaaaa-1111-2222-3333-444444444444'
LNX = 'cccccccc-1111-2222-3333-444444444444'
TCP = 'dddddddd-1111-2222-3333-444444444444'

AGREED = {
    'Started from: USB stick', 'Started from: this PC (installed thin client)',
    'Thin client', 'Thin client (from this stick)', 'Thin client (installed on this PC)',
    'Check this PC', 'Install the thin client on this PC', 'Update the installed thin client from this stick',
    'Reset this thin client', 'Reset the installed thin client', 'Remove the installed thin client',
    'Remove {} (keep the thin client)', 'Make a new stick', 'Erase this PC and install the thin client only',
    "A thin-client stick is plugged in. To start from it, restart and choose the USB stick in the PC's start-up menu "
    '(usually F12).',
    "Updating the installed thin client from this stick… Don't remove the stick.",
    'Done. The new version starts at the next restart. Press Enter to restart.',
    'The update did not work. The installed thin client was not changed. Press Enter to go back.',
    'This could not be started. Nothing was changed. Press Enter to go back.',
    # P296 follow-up (owner, 20 December 2026): the stick is older than the installed thin client
    'Update this stick from the installed thin client',
    "Updating this stick from the installed thin client… Don't remove the stick.",
    'Done. This stick now has {}, the same as this PC. Press Enter to restart.',
    'The stick could not be updated. Nothing was changed. Press Enter to go back.',
    # Desk room (owner, 22 December 2026: "agree all eight screens and option a"; Table 7 and Decision 4)
    'Set up desks on this PC', 'Making room for desks…',
    'The thin client is updated. Desks could not be set up on this PC; it runs one desk. Press Enter to restart.',
    # "Set up desks on this PC" ends (owner, 22 December 2026: "yes, agree all four texts")
    'Done. The desks are set up at the next restart. Press Enter to restart.',
    'Desks could not be set up on this PC; it runs one desk. Press Enter to restart.',
}
# Placeholders, not agreed (20 December 2026): shown until the owner agrees the words (guide section 18.9)
PLACEHOLDERS = {
    'Done. The new version starts after the PC has restarted twice. Press Enter to restart.',
    'The update could not start on this PC. It is still on the previous version; nothing was changed.',
}


def load_menu(name='thinclient-menu'):
    sys.dont_write_bytecode = True   # never a compiled copy in the folder that is copied into the image
    os.environ['THINCLIENT_LIB'] = str(LIB)
    module_name = name.replace('-', '_') + '_p296_test'
    loader = importlib.machinery.SourceFileLoader(module_name, str(SBIN / name))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def part(path, **kw):
    out = {'path': path, 'type': 'part', 'label': '', 'partlabel': '', 'parttype': '', 'fstype': '', 'partuuid': '',
           'uuid': '', 'mountpoints': [None]}
    out.update(kw)
    return out


def disk(path, *children, rm=False, tran='nvme', pttype='gpt'):
    return {'path': path, 'type': 'disk', 'rm': rm, 'tran': tran, 'pttype': pttype, 'children': list(children)}


def stick(path='/dev/sdb'):
    return disk(path, part(path + '1', label='TC_EFI'), part(path + '2', label='TC_A'), part(path + '3', label='TC_B'),
                part(path + '4', label='TC_DATA'), rm=True, tran='usb')


def desktop_pc():
    return disk('/dev/nvme0n1', part('/dev/nvme0n1p1', parttype=tcothers.ESP_TYPE, partuuid=TCP),
                part('/dev/nvme0n1p3', fstype='ntfs', partuuid=WIN),
                part('/dev/nvme0n1p5', fstype='vfat', label='TC_DATA', uuid='ABCD-1234'))


def system(name, kind='windows', key=WIN, ident=''):
    return {'name': name, 'kind': kind, 'key': key, 'id': ident, 'disk': desktop_pc()}


def found(case='stick', **kw):
    out = {'case': case, 'uefi': True, 'others': [], 'installed': None, 'state': {}, 'newer': False,
           'stick_in': False, 'blank': False, 'used': True, 'running': '/dev/sdb'}
    out.update(kw)
    return out


SETUP = {'disk': desktop_pc(), 'layout': 'desktop',
         'parts': {'TC_DATA': part('/dev/nvme0n1p5', label='TC_DATA', uuid='ABCD-1234')}}


class TheLines(unittest.TestCase):
    def setUp(self):
        self.mod = load_menu()

    def texts(self, facts):
        return [text for text, _ in self.mod.lines(facts)]

    def test_only_the_agreed_texts(self):
        texts = {value for name, value in vars(self.mod).items() if name.isupper() and isinstance(value, str)
                 and (' ' in value) and not value.startswith(('/', 'thinclient'))}
        texts |= set(self.mod.HEADING.values())
        self.assertEqual(texts, AGREED | PLACEHOLDERS)

    def test_a_start_from_the_pcs_own_disk(self):
        self.assertEqual(self.texts(found('disk', others=[system('Windows')])),
                         ['Thin client', 'Windows', 'Reset this thin client', 'Make a new stick'])
        self.assertEqual(self.texts(found('disk')), ['Thin client', 'Reset this thin client', 'Make a new stick'])
        self.assertEqual(self.texts(found('disk', used=True)), self.texts(found('disk')), 'never erase on a disk start')
        self.assertEqual(self.mod.HEADING['disk'], 'Started from: this PC (installed thin client)')

    def test_a_stick_on_a_pc_with_nothing_installed(self):
        self.assertEqual(self.texts(found(others=[system('Windows')])),
                         ['Thin client (from this stick)', 'Windows', 'Check this PC',
                          'Install the thin client on this PC', 'Erase this PC and install the thin client only',
                          'Make a new stick'])
        self.assertEqual(self.mod.lines(found())[2][1], ('tool', 'install'))
        self.assertEqual(self.mod.lines(found())[3][1], ('tool', 'erase'))
        # a blank PC: the install takes the whole disk, so no erase line (owner, 18 December 2026)
        self.assertEqual(self.texts(found(used=False, blank=True)),
                         ['Thin client (from this stick)', 'Check this PC', 'Install the thin client on this PC',
                          'Make a new stick'])

    def test_an_old_bios_pc_offers_the_install_on_a_blank_disk_and_the_erase_otherwise(self):
        texts = self.texts(found(uefi=False))
        self.assertNotIn('Install the thin client on this PC', texts)
        self.assertIn('Erase this PC and install the thin client only', texts, 'the old-BIOS-PC way in')
        menu = self.mod.lines(found(uefi=False, blank=True, used=False))
        self.assertIn(('Install the thin client on this PC', ('tool', 'install-bios')), menu)
        self.assertNotIn('Erase this PC and install the thin client only', [t for t, _ in menu])

    def test_a_stick_on_a_pc_with_the_thin_client_installed(self):
        facts = found(installed=SETUP, newer=True, state={'slot': 'A', 'staged_ok': '1'},
                      others=[system('Windows'), system('Linux', 'linux', LNX)])
        self.assertEqual(self.texts(facts),
                         ['Thin client (from this stick)', 'Thin client (installed on this PC)', 'Windows', 'Linux',
                          'Check this PC', 'Update the installed thin client from this stick',
                          'Reset the installed thin client', 'Remove the installed thin client',
                          'Remove Windows (keep the thin client)', 'Remove Linux (keep the thin client)',
                          'Make a new stick'])
        facts['newer'] = False
        self.assertNotIn('Update the installed thin client from this stick', self.texts(facts), 'only when newer')
        # Owner, 20 December 2026 ("go"): every installed version takes it now, also one from before the staged
        # update (replaces 19 December's "only where its boot state says so"); not while it moves to systemd-boot
        for state in ({'slot': 'A'}, {}, {'slot': 'A', 'staged_ok': ''}, {'slot': 'A', 'sdboot': 'on'},
                      {'slot': 'A', 'staged_ok': '0', 'sdboot': 'failed'}):
            older = found(installed=SETUP, newer=True, state=state)
            self.assertIn('Update the installed thin client from this stick', self.texts(older), state)
        moving = found(installed=SETUP, newer=True, state={'slot': 'A', 'sdboot': 'trial'})
        self.assertNotIn('Update the installed thin client from this stick', self.texts(moving))
        self.assertIn('Reset the installed thin client', self.texts(moving), 'its other lines stay')
        self.assertIn('Update the installed thin client from this stick',
                      self.texts(found(installed=SETUP, newer=True, state={'slot': 'B', 'staged_ok': '1'})))
        facts['others'] = []
        self.assertEqual(self.texts(facts),
                         ['Thin client (from this stick)', 'Thin client (installed on this PC)', 'Check this PC',
                          'Reset the installed thin client', 'Remove the installed thin client',
                          'Make a new stick'])
        # Owner, 20 December 2026 ("just remove 2nd lane from bottom"): never with a thin client installed
        for used in (True, False):
            self.assertNotIn('Erase this PC and install the thin client only',
                             self.texts(found(installed=SETUP, used=used, uefi=used)))

    def test_the_stick_notice_shows_on_a_disk_start_only(self):
        self.assertEqual(self.mod.notice(found('disk', stick_in=True)), self.mod.STICK_IN)
        self.assertEqual(self.mod.notice(found('disk')), '')
        self.assertEqual(self.mod.notice(found('stick', stick_in=True)), '')


class WhatThePCHas(unittest.TestCase):
    def setUp(self):
        self.mod = load_menu()
        self.cmd = Path(tempfile.mkdtemp()) / 'cmdline'
        self.cmd.write_text('boot=live tc_slot=A\n', encoding='utf-8')
        self.mod.CMDLINE = str(self.cmd)

    def test_where_the_pc_started(self):
        devs = [stick(), desktop_pc()]
        self.assertEqual(self.mod.started_case(devs, '/dev/sdb'), 'stick')
        self.assertEqual(self.mod.started_case(devs, '/dev/nvme0n1'), 'disk', 'a disk written with the stick layout')
        self.assertEqual(self.mod.started_case(devs, ''), 'stick', 'not known: a stick')
        self.cmd.write_text('boot=live tc_route=desktop tc_slot=A\n', encoding='utf-8')
        self.assertEqual(self.mod.started_case(devs, ''), 'disk')

    def test_the_installed_thin_client_is_found_on_the_pcs_own_disks_only(self):
        setup = self.mod.installed_setup([stick(), desktop_pc()], '/dev/sdb')
        self.assertEqual((setup['disk']['path'], setup['layout']), ('/dev/nvme0n1', 'desktop'))
        layout = disk('/dev/sda', part('/dev/sda1', label='TC_EFI'), part('/dev/sda2', label='TC_A'),
                      part('/dev/sda3', label='TC_B'), part('/dev/sda4', label='TC_DATA'), tran='sata')
        self.assertEqual(self.mod.installed_setup([stick(), layout], '/dev/sdb')['layout'], 'disk')
        self.assertIsNone(self.mod.installed_setup([stick(), stick('/dev/sdc')], '/dev/sdb'), 'another stick: no')
        self.assertIsNone(self.mod.installed_setup([layout], '/dev/sda'), 'never the disk this start came from')

    def test_a_plugged_in_stick(self):
        self.assertTrue(self.mod.stick_plugged_in([desktop_pc(), stick()], '/dev/nvme0n1'))
        self.assertFalse(self.mod.stick_plugged_in([desktop_pc(), disk('/dev/sdc', rm=True, tran='usb')],
                                                   '/dev/nvme0n1'), 'a USB disk that is not a thin-client stick')

    def test_a_blank_disk(self):
        self.assertTrue(self.mod.used_disk([desktop_pc()]))
        self.assertFalse(self.mod.used_disk([disk('/dev/sda', pttype='', tran='sata'), stick()]), 'a stick: never')
        self.assertTrue(self.mod.blank_disk([disk('/dev/sda', pttype='', tran='sata')]))
        self.assertFalse(self.mod.blank_disk([desktop_pc()]))
        self.assertFalse(self.mod.blank_disk([disk('/dev/sdc', pttype='', rm=True, tran='usb')]), 'never a stick')

    def test_newer(self):
        self.assertTrue(self.mod.newer('20261218', '20261216'))
        self.assertTrue(self.mod.newer('20261218.2', '20261218.1'))
        self.assertFalse(self.mod.newer('20261216', '20261216'))
        self.assertFalse(self.mod.newer('20261216', '20261218'))
        self.assertFalse(self.mod.newer('20261218', ''), 'an installed version not read is never overwritten')


class Tools(unittest.TestCase):
    def setUp(self):
        self.mod = load_menu()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / 'cmdline').write_text('boot=live quiet tc_slot=A tc_loader=grub-pc tc_menu=1 tc_wait=5\n')
        self.mod.CMDLINE = str(self.root / 'cmdline')
        self.mod.TOOL_CMDLINE = str(self.root / 'tool-cmdline')

    def run_tool(self, facts, action):
        calls = []

        def fake(command, **kw):
            calls.append((command, kw.get('env') or {}))
            return subprocess.CompletedProcess(command, 0)
        with mock.patch.object(self.mod.subprocess, 'run', fake):
            result = self.mod.run_tool(facts, action)
        return result, calls

    def test_a_tool_runs_here_with_its_mode(self):
        result, calls = self.run_tool(found(), ('tool', 'makestick'))
        self.assertEqual(result, 0)
        self.assertEqual(calls[0][0], [self.mod.INSTALL])
        line = (self.root / 'tool-cmdline').read_text()
        self.assertEqual(line, 'boot=live quiet tc_slot=A tc_loader=grub-pc tc_mode=makestick '
                               'systemd.unit=thinclient-install.target\n')
        self.assertEqual(calls[0][1]['THINCLIENT_CMDLINE'], str(self.root / 'tool-cmdline'))

    def test_reset_the_installed_thin_client_names_its_tc_data_and_its_title(self):
        _, calls = self.run_tool(found(installed=SETUP), ('tool', 'reset-installed'))
        self.assertIn(' tc_mode=reset systemd.unit=thinclient-install.target tc_data=ABCD-1234',
                      (self.root / 'tool-cmdline').read_text())
        self.assertEqual(calls[0][1]['THINCLIENT_SCREEN_TITLE'], 'Reset the installed thin client')
        bad = dict(SETUP, parts={'TC_DATA': part('/dev/x', uuid='')})
        self.assertEqual(self.run_tool(found(installed=bad), ('tool', 'reset-installed')), ('refused', []))

    def test_remove_windows_and_the_bios_install(self):
        self.run_tool(found(), ('tool', 'remove-os', system('Windows')))
        self.assertIn(f'tc_mode=remove systemd.unit=thinclient-install.target tc_os={WIN}',
                      (self.root / 'tool-cmdline').read_text())
        _, calls = self.run_tool(found(uefi=False, blank=True), ('tool', 'install-bios'))
        self.assertIn('tc_mode=erase', (self.root / 'tool-cmdline').read_text())
        self.assertEqual(calls[0][1]['THINCLIENT_SCREEN_TITLE'], 'Install the thin client on this PC')
        _, calls = self.run_tool(found(), ('tool', 'erase'))   # its own screens and title, unchanged
        self.assertIn('tc_mode=erase systemd.unit=thinclient-install.target', (self.root / 'tool-cmdline').read_text())
        self.assertNotIn('THINCLIENT_SCREEN_TITLE', calls[0][1])

    def test_the_screens_take_only_their_agreed_titles(self):
        reset = (SBIN / 'thinclient-reset').read_text(encoding='utf-8')
        self.assertIn("TITLES = ('Reset this thin client', 'Reset the installed thin client')", reset)
        erase = (SBIN / 'thinclient-erase-install').read_text(encoding='utf-8')
        self.assertIn("TITLES = ('Erase this PC and install the thin client only', 'Install the thin client on this "
                      "PC')", erase)
        for text in (reset, erase):
            self.assertIn('(title if title in TITLES else TITLES[0])', text)

    def test_the_thin_client_starts_in_this_start(self):
        mark = self.root / 'mark'
        mark.write_text('how=sdboot\n')
        self.mod.MARK = str(mark)
        with mock.patch.object(self.mod.subprocess, 'run') as run:
            self.assertEqual(self.mod.start_thin_client(), 0)
        self.assertFalse(mark.exists(), 'the thin client\'s units check the mark')
        run.assert_called_once_with(['systemctl', '--no-block', 'isolate', 'graphical.target'])

    def test_without_the_mark_nothing_shows(self):
        self.mod.MARK = str(self.root / 'none')
        self.assertEqual(self.mod.main(), 2)


LISTING = ('BootOrder: 0003,0000\n'
           f'Boot0000* Windows Boot Manager\tHD(1,GPT,{TCP},0x800,0x32000)/File(\\EFI\\Microsoft\\Boot\\bootmgfw.efi)\n'
           f'Boot0003* Thin Client\tHD(1,GPT,{TCP},0x800,0x32000)/File(\\EFI\\thinclient\\shimx64.efi)\n'
           f'Boot0005* ubuntu\tHD(1,GPT,{TCP},0x800,0x32000)/File(\\EFI\\ubuntu\\shimx64.efi)\n')


class StartedOnce(unittest.TestCase):
    def setUp(self):
        self.mod = load_menu()

    def start(self, facts, action, listing=LISTING):
        calls = []
        self.efivars = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.efivars, True)
        with mock.patch.object(self.mod, 'efibootmgr', side_effect=lambda args: calls.append(args) or listing), \
                mock.patch.object(self.mod, 'EFIVARS', str(self.efivars)), \
                mock.patch.object(self.mod.subprocess, 'run') as run:
            result = self.mod.start_once(facts, action)
        return result, calls, run

    def one_shot(self):
        path = self.efivars / f'LoaderEntryOneShot-{self.mod.LOADER_GUID}'
        return path.read_bytes()[4:].decode('utf-16-le').rstrip('\0') if path.exists() else ''

    def test_the_installed_thin_client_starts_its_own_line_once_not_the_lists_default(self):
        # Windows first, the remaining cases (owner, 24 December 2026): with boot_menu.default "other" the installed
        # thin client's list starts Windows by default, so the stick's route names the thin client's good line too
        self.start(found(installed=SETUP, state={'slot': 'B'}), ('installed',))
        self.assertEqual(self.one_shot(), 'tc-z1-good-B')
        self.start(found(installed=SETUP, state={'slot': 'A', 'trial': 'B'}), ('installed',))
        self.assertEqual(self.one_shot(), '', 'a version on trial: the list starts the trial by itself')
        self.start(found(), ('system', system('Windows')))
        self.assertEqual(self.one_shot(), '', 'Windows chosen: no line of ours')

    def test_after_an_update_from_the_stick_the_thin_client_starts_once(self):
        self.efivars = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.efivars, True)
        for way, want in (('staged', 'tc-z1-good-A'), ('sealed', 'tc-z1-good-A'), ('trial', '')):
            facts = found(installed=SETUP, state={'slot': 'A'})
            facts['way'] = way
            for name in os.listdir(self.efivars):
                os.unlink(self.efivars / name)
            with mock.patch.object(self.mod, 'efibootmgr', return_value=LISTING), \
                    mock.patch.object(self.mod, 'EFIVARS', str(self.efivars)):
                self.mod.start_installed_next(facts)
            self.assertEqual(self.one_shot(), want, way)

    def test_windows_linux_and_the_installed_thin_client_through_the_firmware(self):
        result, calls, run = self.start(found(), ('system', system('Windows')))
        self.assertEqual((result, calls[-1]), (0, ['-n', '0000']))
        run.assert_called_once_with(['systemctl', 'reboot'])
        _, calls, _ = self.start(found(), ('system', system('Linux', 'linux', LNX, 'ubuntu')))
        self.assertEqual(calls[-1], ['-n', '0005'])
        _, calls, _ = self.start(found(installed=SETUP), ('installed',))
        self.assertEqual(calls[-1], ['-n', '0003'])

    def test_no_entry_is_refused_and_nothing_restarts(self):
        result, calls, run = self.start(found(), ('system', system('Windows')), listing='BootOrder: 0001\n')
        self.assertEqual(result, 'refused')
        self.assertEqual(calls, [['-v']])
        run.assert_not_called()

    def test_an_old_bios_pc_asks_the_sticks_grub(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / 'EFI/debian').mkdir(parents=True)
        self.mod.write_state(str(root / 'EFI/debian/grubenv'), {'slot': 'A'})

        @contextlib.contextmanager
        def mounted(device, rw=False):
            yield str(root)
        with mock.patch.object(self.mod, 'mounted', mounted), \
                mock.patch.object(self.mod.tcown, 'own_partition', return_value=str(root)), \
                mock.patch.object(self.mod.subprocess, 'run'):
            self.assertEqual(self.mod.start_once(found(uefi=False), ('installed',)), 0)
        state = self.mod.read_state(str(root / 'EFI/debian/grubenv'))
        self.assertEqual(state, {'slot': 'A', 'tc_once': 'own'})
        self.assertEqual(os.path.getsize(root / 'EFI/debian/grubenv'), 1024)
        self.assertEqual(self.mod.start_once(found('disk', uefi=False), ('system', system('Windows'))), 'refused')


class UpdateFromTheStick(unittest.TestCase):
    def setUp(self):
        self.mod = load_menu()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        medium = self.root / 'medium'
        (medium / 'live').mkdir(parents=True)
        for name, blob in (('vmlinuz', b'k2'), ('initrd.img', b'i2'), ('live/filesystem.squashfs', b's2'),
                           ('latest.json', b'{}'), ('latest.json.sig', b'sig'), ('boot.tar', b'b'),
                           ('install.tar', b't'), ('version', b'v2\n')):
            (medium / name).write_bytes(blob)
        self.mod.MEDIUM = str(medium)
        self.devices = {}
        self.verify = subprocess.CompletedProcess([], 0, 'verified v2\n', '')

        @contextlib.contextmanager
        def mounted(device, rw=False):
            folder = self.root / 'parts' / device.strip('/').replace('/', '_')
            folder.mkdir(parents=True, exist_ok=True)
            yield str(folder)
        self.mounted = mounted
        real_run = self.mod.run

        def run(command, check=True):
            if command[0] == self.mod.VERIFY_SLOT:
                self.checked = command
                return self.verify
            return real_run(command, check)
        self.patches = [mock.patch.object(self.mod, 'mounted', mounted), mock.patch.object(self.mod, 'run', run)]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def folder(self, device):
        return self.root / 'parts' / device.strip('/').replace('/', '_')

    def desktop(self, state):
        data = self.folder('/dev/nvme0n1p5')
        (data / 'live').mkdir(parents=True)
        (data / 'live/version').write_text('v1\n')
        (data / 'live-b').mkdir()
        (data / 'live-b/old').write_text('x')
        return found(installed=SETUP, state=dict({'staged_ok': '1'}, **state), newer=True)

    def test_a_desktop_gets_the_version_in_its_idle_folder_and_the_mark(self):
        facts = self.desktop({'slot': 'A', 'version_a': 'v1'})
        self.assertTrue(self.mod.update_installed(facts))
        data = self.folder('/dev/nvme0n1p5')
        self.assertEqual(sorted(os.listdir(data / 'live-b')), ['boot.tar', 'filesystem.squashfs', 'initrd.img',
                                                               'latest.json', 'latest.json.sig', 'version', 'vmlinuz'])
        self.assertEqual((data / 'live-b/version').read_text(), 'v2\n')
        self.assertEqual((data / 'live/version').read_text(), 'v1\n', 'the running version is not touched')
        mark = json.loads((data / 'update-staged.json').read_text())
        self.assertEqual((mark['version'], mark['slot']), ('v2', 'B'))
        self.assertEqual(self.checked[1:], ['check', str(data / 'live-b'), str(data / 'live-b/filesystem.squashfs')])

    def test_the_stick_layout_on_a_pc_disk(self):
        layout = {'disk': disk('/dev/sda'), 'layout': 'disk',
                  'parts': {n: part(f'/dev/sda{i}', label=n) for i, n in
                            enumerate(('TC_EFI', 'TC_A', 'TC_B', 'TC_DATA'), 1)}}
        facts = found(installed=layout, state={'slot': 'B', 'version_b': 'v1', 'staged_ok': '1'}, newer=True)
        self.assertTrue(self.mod.update_installed(facts))
        slot = self.folder('/dev/sda2')
        self.assertEqual((slot / 'live/filesystem.squashfs').read_bytes(), b's2')
        self.assertTrue((slot / 'install.tar').exists())
        mark = json.loads((self.folder('/dev/sda4') / 'update-staged.json').read_text())
        self.assertEqual((mark['version'], mark['slot']), ('v2', 'A'))

    def test_nothing_is_marked_when_it_does_not_work(self):
        facts = self.desktop({'slot': 'A', 'version_a': 'v1', 'trial': 'B'})
        self.assertFalse(self.mod.update_installed(facts), 'one trial at a time')
        self.verify = subprocess.CompletedProcess([], 3, 'refused a file does not match\n', '')
        facts['state'] = {'slot': 'A', 'staged_ok': '1'}
        self.assertFalse(self.mod.update_installed(facts))
        self.assertFalse((self.folder('/dev/nvme0n1p5') / 'update-staged.json').exists())
        facts['newer'] = False
        self.verify = subprocess.CompletedProcess([], 0, 'verified v2\n', '')
        self.assertFalse(self.mod.update_installed(facts), 'never an older or the same version')

    def older(self, state, layout=None):
        """An installed version from before the staged update (no staged_ok), with its systemd-boot lines."""
        facts = self.desktop(state) if layout is None else found(installed=layout, state=state, newer=True)
        facts['state'].pop('staged_ok', None)
        self.efivars = self.root / 'efivars'
        self.efivars.mkdir(exist_ok=True)
        for name, value in (('EFIVARS', str(self.efivars)),
                            ('cmdline', lambda: 'BOOT_IMAGE=/live/vmlinuz boot=live quiet tc_slot=A tc_boot=current')):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        return facts

    def one_shot(self):
        blob = (self.efivars / f'LoaderEntryOneShot-{self.mod.LOADER_GUID}').read_bytes()
        self.assertEqual(blob[:4], b'\x07\x00\x00\x00', 'non-volatile, boot and runtime access')
        return blob[4:].decode('utf-16-le').rstrip('\0')

    def test_an_older_desktop_gets_a_line_of_its_own_sealed_by_its_good_start(self):
        # Owner, 20 December 2026 ("go"): a version from before the staged update cannot seal its vault for a version
        # written from a stick. Its good start seals every tc-z* line, so the stick writes one (sorted first) and makes
        # the next start the good line, once; the new version starts at the restart after.
        facts = self.older({'slot': 'A', 'version_a': 'v1', 'sdboot': 'on'})
        data = self.folder('/dev/nvme0n1p5')
        (data / 'update-gave-way.json').write_text('{}')
        self.assertTrue(self.mod.update_installed(facts))
        self.assertEqual(facts['way'], 'sealed')
        self.assertEqual((data / 'live-b/version').read_text(), 'v2\n')
        self.assertFalse((data / 'update-staged.json').exists(), 'no staged mark: this version would not read it')
        self.assertFalse((data / 'update-gave-way.json').exists(), 'an earlier give-way is no longer news')
        self.assertEqual(os.listdir(data / 'loader/entries'), ['tc-z9-Stick-B+3-0.conf'])
        text = (data / 'loader/entries/tc-z9-Stick-B+3-0.conf').read_text()
        self.assertIn('linux /live-b/vmlinuz\ninitrd /live-b/initrd.img\n', text)
        self.assertIn(' tc_slot=B tc_data=ABCD-1234 tc_boot=stick ', text)
        self.assertIn('options boot=live quiet toram ', text, 'the version\'s own line, without what a start adds')
        self.assertNotIn('tc_boot=current', text)
        self.assertEqual(self.one_shot(), 'tc-z1-good-A')
        state = self.mod.read_state(str(data / 'grubenv'))
        self.assertEqual((state.get('version_b'), state.get('trial', '')), ('v2', ''), 'no trial: the line does it')
        # systemd-boot sorts lines without a sort key by name, highest first: this one is the default
        self.assertEqual(sorted(['tc-z1-good-A', 'tc-z2-trial-B', 'tc-z9-Stick-B'], reverse=True)[0], 'tc-z9-Stick-B')
        # an older version's systemd-boot code never removes it (its names are lower case) but seals it (tc-z*)
        self.assertIsNone(self.mod.tcsdboot.COUNTED.match('tc-z9-Stick-B+3-0.conf'))
        self.assertIsNone(self.mod.tcsdboot.PLAIN.match('tc-z9-Stick-B.conf'))

    def test_an_older_stick_layout_disk_gets_its_start_files_on_tc_efi(self):
        layout = {'disk': disk('/dev/sda'), 'layout': 'disk',
                  'parts': {n: part(f'/dev/sda{i}', label=n) for i, n in
                            enumerate(('TC_EFI', 'TC_A', 'TC_B', 'TC_DATA'), 1)}}
        facts = self.older({'slot': 'B', 'version_b': 'v1', 'sdboot': 'on'}, layout)
        efi = self.folder('/dev/sda1')
        (efi / 'EFI/debian').mkdir(parents=True)
        self.mod.write_state(str(efi / 'EFI/debian/grubenv'), dict(facts['state']))
        self.assertTrue(self.mod.update_installed(facts))
        self.assertEqual((efi / 'EFI/thinclient/stick-A/vmlinuz').read_bytes(), b'k2')
        self.assertEqual((efi / 'EFI/thinclient/stick-A/initrd.img').read_bytes(), b'i2')
        text = (efi / 'loader/entries/tc-z9-Stick-A+3-0.conf').read_text()
        self.assertIn('linux /EFI/thinclient/stick-A/vmlinuz\n', text)
        self.assertIn('live-media=/dev/disk/by-label/TC_A tc_slot=A tc_boot=stick ', text)
        self.assertEqual(self.one_shot(), 'tc-z1-good-B')
        self.assertEqual(self.mod.read_state(str(efi / 'EFI/debian/grubenv')).get('version_a'), 'v2')
        self.assertFalse((self.folder('/dev/sda4') / 'update-staged.json').exists())

    def test_an_older_version_started_by_grub_gets_a_trial(self):
        # A PC GRUB starts seals its vault to Secure Boot only (PCR 7): the trial opens it, as a network update's does
        facts = self.older({'slot': 'A', 'version_a': 'v1'})
        self.assertTrue(self.mod.update_installed(facts))
        self.assertEqual(facts['way'], 'trial')
        data = self.folder('/dev/nvme0n1p5')
        state = self.mod.read_state(str(data / 'grubenv'))
        self.assertEqual((state['trial'], state['tries'], state['version_b']), ('B', '2', 'v2'))
        self.assertFalse((data / 'loader').exists())
        self.assertFalse((self.efivars / f'LoaderEntryOneShot-{self.mod.LOADER_GUID}').exists())

    def test_an_install_moving_to_systemd_boot_is_never_written(self):
        facts = self.older({'slot': 'A', 'version_a': 'v1', 'sdboot': 'trial'})
        self.assertFalse(self.mod.update_installed(facts))
        data = self.folder('/dev/nvme0n1p5')
        self.assertEqual(os.listdir(data / 'live-b'), ['old'], 'the idle slot is not touched')
        self.assertFalse((data / 'update-staged.json').exists())
        facts['state'] = {'slot': 'A', 'version_a': 'v1', 'sdboot': 'on'}
        facts['uefi'] = False
        self.assertFalse(self.mod.update_installed(facts), 'the one-time start needs UEFI')
        self.assertEqual(os.listdir(data / 'live-b'), ['old'])

    def test_the_notice_after_an_update_gave_way(self):
        # The placeholder text (not agreed) above the menu when the installed thin client's last update gave way
        self.assertEqual(self.mod.GAVE_WAY_TEXT, 'The update could not start on this PC. It is still on the previous '
                                                 'version; nothing was changed.')
        source = (SBIN / 'thinclient-menu').read_text(encoding='utf-8')
        self.assertIn("GAVE_WAY_TEXT = 'The update could not start", source)
        self.assertIn('# agreed, 20 December 2026', source[source.index('GAVE_WAY_TEXT ='):].splitlines()[0])
        self.assertIn('# agreed, 20 December 2026', source[source.index('UPDATED_TWICE ='):].splitlines()[0])
        self.assertEqual(self.mod.notice(found(installed=SETUP, gave_way=True)), self.mod.GAVE_WAY_TEXT)
        self.assertEqual(self.mod.notice(found(installed=SETUP)), '')
        self.assertEqual(self.mod.notice(found('disk', stick_in=True, gave_way=True)), self.mod.STICK_IN)

    def test_the_note_is_read_from_the_boot_state_read_only(self):
        # facts(): the installed thin client's boot state is read through a read-only mount, nothing else is opened
        # (P296 follow-up: and its good slot, read-only, for its short number)
        modes = []

        @contextlib.contextmanager
        def mounted(device, rw=False):
            modes.append((device, rw))
            folder = self.folder(device)
            folder.mkdir(parents=True, exist_ok=True)
            yield str(folder)
        data = self.folder('/dev/nvme0n1p5')
        data.mkdir(parents=True)
        self.mod.write_state(str(data / 'grubenv'), {'slot': 'A', 'version_a': 'v1', 'staged_ok': '1'})
        with mock.patch.object(self.mod, 'mounted', mounted), \
                mock.patch.object(self.mod, 'devices', lambda: [stick(), desktop_pc()]), \
                mock.patch.object(self.mod.tcown, 'own_disk', lambda: '/dev/sdb'), \
                mock.patch.object(self.mod.tcothers, 'find', lambda devs, run: []), \
                mock.patch.object(self.mod, 'log', lambda text: None):
            facts = self.mod.facts()
            self.assertEqual(modes, [('/dev/nvme0n1p5', False)] * 3,
                             'the boot state, the give-way marker and the short number')
            self.assertTrue(facts['newer'])
            self.assertFalse(facts['gave_way'])
            self.assertIn(self.mod.UPDATE, [t for t, _ in self.mod.lines(facts)])
            self.mod.write_state(str(data / 'grubenv'), {'slot': 'A', 'version_a': 'v1', 'sdboot': 'trial'})
            (data / 'update-gave-way.json').write_text('{}')
            facts = self.mod.facts()
            self.assertNotIn(self.mod.UPDATE, [t for t, _ in self.mod.lines(facts)], 'moving to systemd-boot')
            self.assertTrue(facts['gave_way'])

    def test_the_screens(self):
        shown = []
        with mock.patch.object(self.mod, 'show', lambda h, t: shown.append(t)), \
                mock.patch.object(self.mod, 'wait_enter', lambda h, t: shown.append(t)), \
                mock.patch.object(self.mod, 'update_installed', return_value=False):
            self.assertEqual(self.mod.do_update(found(installed=SETUP), 'h'), 'back')
        self.assertEqual(shown, [self.mod.UPDATING, self.mod.UPDATE_FAILED])
        shown.clear()
        with mock.patch.object(self.mod, 'show', lambda h, t: shown.append(t)), \
                mock.patch.object(self.mod, 'wait_enter', lambda h, t: shown.append(t)), \
                mock.patch.object(self.mod, 'update_installed', return_value=True), \
                mock.patch.object(self.mod, 'efibootmgr', return_value=LISTING) as fw, \
                mock.patch.object(self.mod.subprocess, 'run') as run:
            self.assertEqual(self.mod.do_update(found(installed=SETUP), 'h'), 0)
        self.assertEqual(shown, [self.mod.UPDATING, self.mod.UPDATED])
        fw.assert_called_with(['-n', '0003'])
        run.assert_called_once_with(['systemctl', 'reboot'])
        shown.clear()

        def sealed(facts):
            facts['way'] = 'sealed'
            return True
        with mock.patch.object(self.mod, 'show', lambda h, t: shown.append(t)), \
                mock.patch.object(self.mod, 'wait_enter', lambda h, t: shown.append(t)), \
                mock.patch.object(self.mod, 'update_installed', sealed), \
                mock.patch.object(self.mod, 'efibootmgr', return_value=LISTING), \
                mock.patch.object(self.mod.subprocess, 'run'):
            self.assertEqual(self.mod.do_update(found(installed=SETUP), 'h'), 0)
        self.assertEqual(shown, [self.mod.UPDATING, self.mod.UPDATED_TWICE], 'an older install: two restarts')

    def test_desk_room_after_the_update_and_its_own_line_at_the_same_version(self):
        # Table 7 and Decision 4 (owner, 22 December 2026)
        shown, made = [], []

        def screens(room, result, action='update'):
            shown.clear()
            made.clear()
            with mock.patch.object(self.mod, 'show', lambda h, t: shown.append(t)), \
                    mock.patch.object(self.mod, 'wait_enter', lambda h, t: shown.append(t)), \
                    mock.patch.object(self.mod, 'update_installed', return_value=True), \
                    mock.patch.object(self.mod, 'make_desk_room', lambda f: made.append(1) or result), \
                    mock.patch.object(self.mod, 'efibootmgr', return_value=LISTING), \
                    mock.patch.object(self.mod.subprocess, 'run') as run:
                act = self.mod.do_update if action == 'update' else self.mod.do_desks
                self.assertEqual(act(found(installed=SETUP, room=room), 'h'), 0)
            run.assert_called_once_with(['systemctl', 'reboot'])
            return list(shown)
        self.assertEqual(screens(True, True), [self.mod.UPDATING, self.mod.MAKING_ROOM, self.mod.UPDATED])
        self.assertEqual(screens(True, False), [self.mod.UPDATING, self.mod.MAKING_ROOM, self.mod.ROOM_FAILED])
        self.assertEqual(screens(False, True), [self.mod.UPDATING, self.mod.UPDATED], 'nothing extra otherwise')
        self.assertEqual(made, [])
        self.assertEqual(screens(True, True, 'desks'), [self.mod.MAKING_ROOM, self.mod.DESKS_DONE])
        self.assertEqual(screens(True, False, 'desks'), [self.mod.MAKING_ROOM, self.mod.DESKS_FAILED])
        self.assertEqual(self.mod.DESKS_DONE, 'Done. The desks are set up at the next restart. Press Enter to restart.')
        self.assertEqual(self.mod.DESKS_FAILED,
                         'Desks could not be set up on this PC; it runs one desk. Press Enter to restart.')
        # the line: at the same version only, where the room is missing and the PC can run desks
        state = {'slot': 'A', 'staged_ok': '1'}
        same = [t for t, _ in self.mod.lines(found(installed=SETUP, same=True, room=True, state=state))]
        self.assertIn('Set up desks on this PC', same)
        self.assertEqual(same.index('Set up desks on this PC'), same.index('Check this PC') + 1)
        self.assertIn(('Set up desks on this PC', ('desks',)),
                      self.mod.lines(found(installed=SETUP, same=True, room=True, state=state)))
        for facts in (found(installed=SETUP, same=True, room=False, state=state),
                      found(installed=SETUP, newer=True, room=True, state=state)):
            self.assertNotIn('Set up desks on this PC', [t for t, _ in self.mod.lines(facts)])

    def test_desk_room_only_on_a_fat32_tc_data_and_never_on_the_sticks_layout(self):
        with mock.patch.object(self.mod, 'log', lambda text: None):
            other = dict(SETUP, parts={'TC_DATA': part('/dev/nvme0n1p5', label='TC_DATA', fstype='ext4')})
            with mock.patch.object(self.mod.tcdeskroom, 'make_room') as make:
                self.assertFalse(self.mod.make_desk_room(found(installed=other)))
                make.assert_not_called()
            fat = dict(SETUP, parts={'TC_DATA': part('/dev/nvme0n1p5', label='TC_DATA', fstype='vfat')})
            with mock.patch.object(self.mod.tcdeskroom, 'make_room', return_value='made') as make:
                self.assertTrue(self.mod.make_desk_room(found(installed=fat)))
            self.assertEqual(make.call_args[0][:3], ('/dev/nvme0n1', '/dev/nvme0n1p5', 512))
            for error in (self.mod.tcdeskroom.Refused('x'), self.mod.tcdeskroom.Failed('y'), OSError('z')):
                with mock.patch.object(self.mod.tcdeskroom, 'make_room', side_effect=error):
                    self.assertFalse(self.mod.make_desk_room(found(installed=fat)))
            self.assertFalse(self.mod.room_wanted(dict(SETUP, layout='disk')))
            with mock.patch.object(self.mod.tcdeskroom, 'needed', return_value=True), \
                    mock.patch.object(self.mod, 'can_run_desks', return_value=(False, 'no')):
                self.assertFalse(self.mod.room_wanted(SETUP))
            with mock.patch.object(self.mod.tcdeskroom, 'needed', return_value=True), \
                    mock.patch.object(self.mod, 'can_run_desks', return_value=(True, '')):
                self.assertTrue(self.mod.room_wanted(SETUP))
            with mock.patch.object(self.mod.tcdeskroom, 'needed', return_value=False), \
                    mock.patch.object(self.mod, 'can_run_desks') as can:
                self.assertFalse(self.mod.room_wanted(SETUP))
                can.assert_not_called()

    def test_the_done_text_follows_the_way(self):
        # Round finding on 20261220-ff8daed (owner, 20 December 2026: "go, 1 & 3 as proposed"): one restart is enough
        # where the installed version restarts into the new one by itself (staged) or tries it at the next start
        # (trial); two where its next start is the version it has, once (sealed). The agreed texts stay.
        for state, way, text in (({'staged_ok': '1', 'sdboot': 'on'}, 'staged', self.mod.UPDATED),
                                 ({'sdboot': 'on'}, 'sealed', self.mod.UPDATED_TWICE),
                                 ({'sdboot': ''}, 'trial', self.mod.UPDATED),
                                 ({'sdboot': 'unsupported'}, 'trial', self.mod.UPDATED)):
            self.assertEqual(self.mod.update_way(state), way, state)
            shown = []

            def written(facts, state=state):
                facts['way'] = self.mod.update_way(state)
                return True
            with mock.patch.object(self.mod, 'show', lambda h, t: shown.append(t)), \
                    mock.patch.object(self.mod, 'wait_enter', lambda h, t: shown.append(t)), \
                    mock.patch.object(self.mod, 'update_installed', written), \
                    mock.patch.object(self.mod, 'efibootmgr', return_value=LISTING), \
                    mock.patch.object(self.mod.subprocess, 'run'):
                self.assertEqual(self.mod.do_update(found(installed=SETUP, state=state), 'h'), 0)
            self.assertEqual(shown, [self.mod.UPDATING, text], way)


class TheStagedVersion(unittest.TestCase):
    """thinclient-stick staged: the installed thin client's next start takes the version written from a stick."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        cmd = self.root / 'cmdline'
        cmd.write_text('boot=live tc_route=desktop tc_data=ABCD-1234 tc_slot=A\n')
        os.environ['THINCLIENT_CMDLINE'] = str(cmd)
        os.environ['THINCLIENT_LIB'] = str(LIB)
        loader = importlib.machinery.SourceFileLoader('thinclient_stick_staged_test', str(SBIN / 'thinclient-stick'))
        spec = importlib.util.spec_from_loader('thinclient_stick_staged_test', loader)
        self.mod = importlib.util.module_from_spec(spec)
        loader.exec_module(self.mod)
        self.mod.CMDLINE = str(cmd)
        self.data = self.root / 'TC_DATA'
        (self.data / 'live-b').mkdir(parents=True)
        (self.data / 'live-b/version').write_text('v2\n')
        self.mod.write_state(str(self.data / 'grubenv'), {'slot': 'A', 'version_a': 'v1'})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.data)
        for name, value in (('mounted', mounted), ('sd_sync', lambda: 0)):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def staged(self, check=0, sealed=True):
        (self.data / 'update-staged.json').write_text(json.dumps({'version': 'v2', 'slot': 'B'}))
        result = subprocess.CompletedProcess([], check, 'verified v2\n', '')
        with mock.patch.object(self.mod.subprocess, 'run', return_value=result) as run, \
                mock.patch.object(self.mod, 'sealed_for_next', return_value=sealed):
            code = self.mod.staged()
        return code, run

    def test_the_version_becomes_the_trial_and_the_pc_restarts(self):
        code, run = self.staged()
        self.assertEqual(code, 1)
        state = self.mod.read_state(str(self.data / 'grubenv'))
        self.assertEqual((state['trial'], state['tries'], state['version_b']), ('B', '2', 'v2'))
        self.assertFalse((self.data / 'update-staged.json').exists(), 'used once')
        run.assert_called_with(['systemctl', 'reboot'])

    def test_a_good_start_notes_that_this_version_takes_a_staged_update(self):
        # Owner, 19 December 2026: the stick's menu reads this from the boot state; written only when it changes.
        unit = self.root / 'thinclient-stick-staged.service'
        unit.write_text('[Unit]\n')
        writes = []
        real = self.mod.write_state
        with mock.patch.object(self.mod, 'STAGED_UNIT', str(unit)), \
                mock.patch.object(self.mod, 'write_state', lambda p, s: writes.append(dict(s)) or real(p, s)):
            self.assertEqual(self.mod.staged_note(), 0)
            state = self.mod.read_state(str(self.data / 'grubenv'))
            self.assertEqual((state['staged_ok'], state['slot'], state['version_a']), ('1', 'A', 'v1'))
            self.assertEqual(self.mod.staged_note(), 0)
            self.assertEqual(len(writes), 1, 'not written again when it is there')
            unit.unlink()   # a version without the staged step takes the note away
            self.assertEqual(self.mod.staged_note(), 0)
        self.assertNotIn('staged_ok', self.mod.read_state(str(self.data / 'grubenv')))
        text = (SBIN / 'thinclient-stick').read_text(encoding='utf-8')
        good = text[text.index('def good():'):text.index("UNTRIED = 'untried'")]
        self.assertIn('staged_note()', good, 'at each good start')
        self.assertLess(good.index('staged_note()'), good.index('seal_refresh()'))
        menu = load_menu()
        self.assertEqual(menu.STAGED_OK, self.mod.STAGED_OK)
        self.assertTrue((ROOT / 'integrations/thinclient/rootfs' / self.mod.STAGED_UNIT.lstrip('/')).is_file())

    def test_a_good_start_notes_the_short_numbers_for_grub(self):
        # P296 follow-up (owner, 20 December 2026): a desktop that GRUB starts shows "Thin client (v1.12)" for a wait
        (self.data / 'live').mkdir()
        (self.data / 'live/version').write_text('20261219-635a278\n')
        (self.data / 'live-b/short-version').write_text('v1.13 test\n')
        self.assertEqual(self.mod.short_note(), 0)
        state = self.mod.read_state(str(self.data / 'grubenv'))
        self.assertEqual((state['short_a'], state['short_b'], state['version_a']), ('v1.12', 'v1.13 test', 'v1'))
        (self.data / 'live-b/short-version').unlink()
        self.assertEqual(self.mod.short_note(), 0)
        self.assertNotIn('short_b', self.mod.read_state(str(self.data / 'grubenv')), 'not known: taken away')
        text = (SBIN / 'thinclient-stick').read_text(encoding='utf-8')
        good = text[text.index('def good():'):text.index("UNTRIED = 'untried'")]
        self.assertLess(good.index('short_note()'), good.index('seal_refresh()'), 'at each good start')

    def test_a_slot_that_fails_its_check_or_its_seal_is_not_tried(self):
        code, _ = self.staged(check=3)
        self.assertEqual(code, 0)
        self.assertNotIn('trial', self.mod.read_state(str(self.data / 'grubenv')))
        code, _ = self.staged(sealed=False)
        state = self.mod.read_state(str(self.data / 'grubenv'))
        self.assertEqual((code, state['trial'], state['untried']), (0, '', 'B'))


class TheWiring(unittest.TestCase):
    def test_the_install_program_hands_over_to_the_menu(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / 'cmdline').write_text('boot=live tc_slot=A\n')
        (root / 'mark').write_text('how=sdboot\n')
        os.environ['THINCLIENT_CMDLINE'] = str(root / 'cmdline')
        mod = load_menu('thinclient-install')
        mod.CMDLINE, mod.MENU_MARK = str(root / 'cmdline'), str(root / 'mark')
        with mock.patch.object(mod.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(mod.main(), 0)
        run.assert_called_once_with([mod.MENU])
        os.unlink(root / 'mark')
        self.assertEqual(mod.main(), 2, 'no menu and no mode: nothing')

    def test_the_units(self):
        service = (UNITS / 'thinclient-install.service').read_text(encoding='utf-8')
        self.assertIn('ConditionPathExists=|/run/thinclient-menu', service)
        for name in ('thinclient-vault.service', 'thinclient-tailnet.service', 'thinclient-enrol.service',
                     'thinclient-stick-update.timer', 'thinclient-stick-staged.service'):
            self.assertIn('ConditionPathExists=!/run/thinclient-menu', (UNITS / name).read_text(encoding='utf-8'),
                          name)
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('"$root/usr/local/sbin/thinclient-menu"', custom)
        self.assertIn('thinclient-menu-generator', custom)
        self.assertIn('systemctl enable thinclient-stick-staged.service', custom)

    def test_the_installers_write_the_same_one_line_layout(self):
        # 19 December 2026, Windows 11 virtual PC: before the thin client had ever started, Space showed the heading and
        # "Windows" (the installer copied the bundle's Windows line). The bundle's esp-entries is empty now, and the
        # installers' upgrade lines take the bundle's own words (no "(new version)", no "(GRUB)").
        ps1 = (MODULE / 'windows/install-thinclient.ps1').read_text(encoding='utf-8')
        sh = (MODULE / 'linux/install-thinclient.sh').read_text(encoding='utf-8')
        for text in (ps1, sh):
            self.assertNotIn('(new version)', text)
            self.assertNotIn('(GRUB)', text)
        # P313 follow-up (21 December 2026): the bundle's own words with the slot's short number, "Thin client (v1.14)"
        self.assertIn("(Sd-Entry $idle $uuid $version (Sd-Title (Join-Path $here 'live')))", ps1)
        self.assertIn('sd_entry "$idle" "$uuid" "$version" "$(sd_title "$bundle/live")" >', sh)
        build = (MODULE / 'build_desktop.sh').read_text(encoding='utf-8')
        self.assertIn('mv "$dest/efi/sd/esp-entries" "$dest/efi/esp-entries"', build, 'the folder is still made')
        lib = (LIB / 'tcsdboot.py').read_text(encoding='utf-8')
        main = lib[lib.index('def main(argv):'):]
        # P313 (owner, 20 December 2026): the PC's own list shows "Windows" from the first start, so the bundle carries
        # Windows' own line again (replaces the 19 December "no Windows line in a new bundle")
        self.assertIn('windows_entry()', main, 'Windows\' line in a new bundle (P313)')

    def test_the_desktops_grub_menu_has_the_one_line_and_its_other_systems(self):
        cfg = (MODULE / 'templates/desktop-grub.cfg').read_text(encoding='utf-8')
        code = '\n'.join(line for line in cfg.splitlines() if not line.lstrip().startswith('#'))
        self.assertIn('set tcstarted="Started from: this PC (installed thin client)"', code)
        self.assertIn('submenu "$tcstarted" --hotkey " " --id thinclient {', code)
        self.assertIn('if [ "$timeout" != 0 -a -n "$tchidden" ]; then\n    set tcmenu=tc_menu=1', code)
        self.assertIn('tc_loader=grub-efi $tcmenu; then', code)
        for old in ('Erase this PC', 'Install on this PC', 'Check PC', 'tc_mode=install', 'tc_mode=erase',
                    'tc_mode=check', '@NAME@'):
            self.assertNotIn(old, code)
        # P313: the tools only on the screen shown for a wait, not in the hidden screen's Space submenu
        hidden, shown = code.split('if [ -n "$tchidden" ]; then\nsubmenu ')[1].split('\nelse\n')
        self.assertNotIn('tc_tools', hidden)
        self.assertIn('set tcmenu=tc_list=1\ntc_thinclient\ntc_others\ntc_tools\nfi', shown)
        self.assertIn('menuentry "Windows" --id tc-other', code, 'the admin\'s "other" default still needs it')

    def test_the_bios_menu_a_stick_starts_at_once_the_pcs_disk_lists_all(self):
        # P313 (owner, 20 December 2026): a stick's GRUB shows no screen (the thin client's own "Press Space for the
        # start menu", tc_keywait=); the PC's own disk on an old BIOS PC shows the whole list (no Space submenu, no
        # tc_menu=1 any more). Replaces P296's one line.
        cfg = (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8')
        code = '\n'.join(line for line in cfg.splitlines() if not line.lstrip().startswith('#'))
        self.assertNotIn('submenu', code)
        self.assertNotIn('tc_menu=1', code)
        self.assertIn('tc_esp=$tcespid $tcmenu $tckeywait; then', code)
        self.assertIn('if [ "$tc_case" != disk ]; then\n  set timeout=0\n  tc_thinclient\nelse\n', code)
        self.assertIn('if [ -n "$stick_wait" ]; then set tckeywait="tc_keywait=$stick_wait"; '
                      'else set tckeywait="tc_keywait=3"; fi', code)
        self.assertIn('if [ "$tc_once" = own ]; then\n  set tc_once=""\n  save_env tc_once', code)
        self.assertIn('menuentry "Reset this thin client"', code)
        self.assertIn('menuentry "Make a new stick"', code)
        for old in ('Erase this PC', 'Install on this PC', 'Check PC', 'tc_mode=install', 'tc_mode=erase',
                    'tc_mode=remove', 'tc_mode=check', '@NAME@'):
            self.assertNotIn(old, code)

    def test_on_an_old_bios_pc_a_menu_opened_by_a_key_stays_until_a_line_is_picked(self):
        # Owner, 19 December 2026, an old BIOS PC with the thin client on its own disk: "it showed the menu for a split
        # second and booted normally without giving me a chance". GRUB 2.12 (normal/menu.c) ends the hidden wait on
        # Shift, Esc or F4 and unsets "timeout": the menu it then shows has no countdown. But core.img's own config
        # read the menu with "configfile", so that menu was a menu inside a menu, and Esc on it ("ESC to return previous
        # menu") left it: normal mode read the menu again, hidden, and the thin client started a second later (shown
        # the same day on a virtual BIOS PC). Now the menu is read once, by normal mode, as the top menu.
        cfg = (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8')
        code = [line.strip() for line in cfg.splitlines() if line.strip() and not line.lstrip().startswith('#')]
        self.assertEqual(code[:2], ['set timeout_style=hidden', 'set timeout=1'], 'hidden, the thin client after 1 s')
        waits = [line for line in code if line.startswith('set timeout')]
        self.assertEqual(waits, ['set timeout_style=hidden', 'set timeout=1', 'set timeout=0'],
                         'P313: a stick\'s 0 (no screen); the PC\'s own disk sets its list\'s wait from menu_wait')
        self.assertNotIn('countdown', '\n'.join(code))
        build = (MODULE / 'build_stick.sh').read_text(encoding='utf-8')
        early = build[build.index("cat > \"$work/early.cfg\" <<'EARLY'"):build.index('\nEARLY\n')]
        self.assertNotIn('configfile', early.split('\n', 1)[1])
        # Space goes to our own start menu, which waits for a key with no time limit
        menu = (SBIN / 'thinclient-menu').read_text(encoding='utf-8')
        self.assertNotRegex(menu, r'(?i)\b(timeout|countdown|alarm)\b')


@unittest.skipUnless(shutil.which('sh'), 'needs a POSIX shell')
class TheGenerator(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / 'efivars').mkdir()

    def run_it(self, cmdline, shown=None, started=None, info=True, init=True):
        (self.root / 'cmdline').write_text(cmdline + '\n')
        (self.root / 'kmsg').write_text('')
        (self.root / 'thinclient-menu').unlink(missing_ok=True)
        for name in ('LoaderInfo', 'LoaderTimeInitUSec'):
            path = self.root / 'efivars' / f'{name}-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'
            if (info if name == 'LoaderInfo' else init and shown is not None):
                path.write_bytes(b'\x06\0\0\0' + 'x'.encode('utf-16-le') + b'\0\0')
            elif path.exists():
                path.unlink()
        for name, value in (('LoaderTimeMenuUSec', shown), ('LoaderTimeExecUSec', started)):
            path = self.root / 'efivars' / f'{name}-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f'
            if value is not None:
                path.write_bytes(b'\x06\0\0\0' + f'{value}'.encode('utf-16-le') + b'\0\0')
        env = dict(os.environ, PATH=getattr(self, 'path', os.environ.get('PATH', '')),
                   TC_MENU_CMDLINE=(self.root / 'cmdline').as_posix(),
                   TC_MENU_EFIVARS=(self.root / 'efivars').as_posix(), TC_MENU_RUN=self.root.as_posix(),
                   TC_MENU_KMSG=(self.root / 'kmsg').as_posix())
        subprocess.run(['sh', GENERATOR.as_posix(), 'n', (self.root / 'early').as_posix(), 'l'], env=env, check=True)
        mark = self.root / 'thinclient-menu'
        return mark.read_text() if mark.exists() else ''

    def test_space_on_grub_opens_the_menu(self):
        self.assertEqual(self.run_it('boot=live tc_slot=A tc_menu=1'), 'how=grub\n')
        if os.name != 'nt':   # Git Bash makes no link to a path that is not there
            self.assertTrue(os.path.lexists(self.root / 'early' / 'default.target'))

    def test_the_thin_client_menu_line_opens_it_even_with_a_wait(self):
        # 20 December 2026: "Thin client menu" on the screen shown for a wait starts with tc_menu=1 and no tc_wait=
        self.assertEqual(self.run_it('boot=live tc_slot=A tc_loader=sdboot tc_menu=1', shown=1500000, started=2000000),
                         'how=menu-line\n')

    def test_a_line_of_the_pcs_own_list_never_opens_it(self):
        # P313 (owner, 20 December 2026): the PC's own disk shows the whole list (the tools are its lines); its thin
        # client lines carry tc_list=1, whether the list timed out, was chosen on, or was opened by Space (a wait of 0)
        for line in ('boot=live tc_slot=A tc_loader=sdboot tc_list=1 tc_wait=5',
                     'boot=live tc_slot=A tc_loader=sdboot tc_list=1'):
            self.assertEqual(self.run_it(line, shown=1500000, started=2000000), '', line)
        self.assertIn('a line of the start list on this PC', (self.root / 'kmsg').read_text())

    def test_a_shown_systemd_boot_screen_opens_it(self):
        self.assertEqual(self.run_it('boot=live tc_slot=A', shown=1500000, started=4000000), 'how=sdboot\n')

    def test_the_variable_is_read_without_a_seek(self):
        # 19 December 2026, a debug virtual PC: efivarfs files cannot be seeked, and `tail -c +5 FILE` returned nothing
        # ("Illegal seek"), so the menu never opened even with LoaderTimeMenuUSec there. Here every tail, head and dd
        # given a file to open refuses as efivarfs does; the generator must read through a pipe.
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        for tool in ('tail', 'head', 'dd'):
            real = shutil.which(tool)
            if not real:
                self.skipTest(f'no {tool}')
            wrapper = bin_dir / tool
            wrapper.write_text('#!/bin/sh\nfor a in "$@"; do case "$a" in if=*) a=${a#if=} ;; esac\n'
                               f'  if [ -f "$a" ]; then echo "{tool}: cannot seek: Illegal seek" >&2; exit 1; fi\n'
                               f'done\nexec "{Path(real).as_posix()}" "$@"\n', newline='\n')
            wrapper.chmod(0o755)
        self.path = bin_dir.as_posix() + os.pathsep + os.environ.get('PATH', '')
        self.assertEqual(self.run_it('boot=live tc_slot=A', shown=1500000, started=4000000), 'how=sdboot\n')
        self.assertEqual(self.run_it('boot=live tc_slot=A tc_wait=5', shown=1000000, started=6000000), '',
                         'LoaderTimeExecUSec read the same way')
        self.assertIn('timed out after its 5 seconds', (self.root / 'kmsg').read_text())

    def test_no_efivarfs_file_is_read_with_a_seek_anywhere(self):
        import re
        for path in (GENERATOR, MODULE / 'rootfs/usr/lib/live/boot/0032-thinclient-own-device'):
            code = '\n'.join(line for line in path.read_text(encoding='utf-8').splitlines()
                              if not line.lstrip().startswith('#'))
            self.assertFalse(re.search(r'\b(tail|head|dd)\b[^|\n]*(EFIVARS|_TC_VARS|efivars)', code), path.name)
            self.assertRegex(code, r'cat "\$\{?(EFIVARS|_TC_VARS)')

    def test_it_says_why_in_the_log(self):
        self.run_it('boot=live tc_slot=A tc_menu=1')
        self.assertEqual((self.root / 'kmsg').read_text(), '<5>thinclient-menu-generator: the start menu opens (grub)\n')
        self.run_it('boot=live tc_slot=A', init=False)
        # 19 December 2026, the virtual PC: systemd-boot sets no times under a hypervisor
        self.assertIn('systemd-boot set no times (a virtual machine: no clock)', (self.root / 'kmsg').read_text())
        self.run_it('boot=live tc_slot=A', info=False)
        self.assertIn('no systemd-boot variables', (self.root / 'kmsg').read_text())
        self.run_it('boot=live tc_slot=A tc_wait=5', shown=1000000, started=6000000)
        self.assertIn('the screen timed out after its 5 seconds', (self.root / 'kmsg').read_text())
        self.run_it('boot=live tc_mode=reset')
        self.assertEqual((self.root / 'kmsg').read_text(), '', 'a tool\'s start says nothing')

    def test_no_key_a_tool_or_a_timed_out_wait_do_not(self):
        self.assertEqual(self.run_it('boot=live tc_slot=A'), '')
        self.assertEqual(self.run_it('boot=live tc_mode=reset tc_menu=1'), '', 'a tool\'s start never')
        self.assertEqual(self.run_it('boot=live tc_slot=A tc_wait=5', shown=1000000, started=6000000), '')
        # 20 December 2026: Enter on "Thin client" on the screen shown for a wait starts the thin client, never our menu
        self.assertEqual(self.run_it('boot=live tc_slot=A tc_wait=5', shown=1000000, started=2000000), '')
        self.assertIn('chosen on the screen shown for 5 seconds', (self.root / 'kmsg').read_text())
        self.assertEqual(self.run_it('boot=live tc_slot=A tc_wait=5'), '', 'no times either')
        self.assertEqual(self.run_it('boot=live tc_slot=A', shown=1000000, started=2000000), 'how=sdboot\n',
                         'the hidden screen (Space) still opens it')


if __name__ == '__main__':
    unittest.main()


class InTheMiddle(unittest.TestCase):
    """Owner, 20 December 2026: the start menu is drawn in the middle of the screen again (since P296 it was at the
    top left); no text changes."""

    def setUp(self):
        self.mod = load_menu()

    def test_the_block_is_centred_with_one_margin(self):
        block = [('Started from: USB stick', 23), ('', 0), ('  Thin client  ', 15)]
        out = self.mod.centred(block, (80, 25))
        # 3 lines on 25 rows: top margin 11; the widest line is 23 wide: left margin (80 - 23) // 2 = 28
        self.assertEqual(out, '\033[12;29HStarted from: USB stick\033[13;29H\033[14;29H  Thin client  ')

    def test_a_line_wider_than_the_screen_starts_at_the_left(self):
        out = self.mod.centred([('x' * 100, 100)], (80, 25))
        self.assertTrue(out.startswith('\033[13;1H'))

    def test_draw_keeps_the_texts_and_the_highlight(self):
        written = []
        with mock.patch.object(self.mod.sys, 'stdout') as out, \
                mock.patch.object(self.mod, 'screen_size', return_value=(100, 30)):
            out.write.side_effect = written.append
            self.mod.draw('Started from: USB stick', '', ['Thin client (from this stick)', 'Check this PC'], 1)
        text = ''.join(written)
        self.assertIn('Thin client (from this stick)', text)
        self.assertIn('\033[7m  Check this PC  \033[0m', text)
        self.assertNotIn('\033[H\033[?25lStarted', text, 'not at the top left any more')


class ShortNumbers(unittest.TestCase):
    """P296 follow-up (owner, 20 December 2026): every published update has a short number, v1.N; a test build shows
    "v1.N test"; the menu's lines carry them as agreed."""

    def setUp(self):
        self.mod = load_menu()

    def texts(self, facts):
        return [text for text, _ in self.mod.lines(facts)]

    def test_the_list_of_published_updates(self):
        table = tcshort.load(MODULE / 'versions.txt')
        self.assertEqual(table[0], ('20261209-f6000dd', 'v1.1'))
        self.assertEqual(table[11], ('20261219-635a278', 'v1.12'))
        # owner, 21 December 2026 ("the version-name fix: in next build"): the published 20261220-02b4f65 is v1.13
        self.assertEqual(table[12], ('20261220-02b4f65', 'v1.13'))
        self.assertEqual(tcshort.for_build('20261219-635a278', table), 'v1.12')
        self.assertEqual(tcshort.for_build('20261220-02b4f65', table), 'v1.13')
        self.assertEqual(tcshort.for_build('20261220-ff8daed', table), f'v1.{len(table) + 1} test',
                         'not published: a test build')
        self.assertEqual(tcshort.listed('20261219-010e9b5', table), '', 'staged, never published')
        for bad in ('a v1.2\n', 'a v1.1\nb v1.3\n', 'a v1.1\na v1.2\n', 'a 1.1\n', 'a v2.1\n'):
            with self.assertRaises(tcshort.ListError, msg=bad):
                tcshort.parse(bad)
        self.assertEqual(tcshort.load('/nonexistent/versions.txt'), [])

    def test_the_release_step_adds_the_next_number(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / 'versions.txt'
        path.write_text('# list\nx-1 v1.1\n', encoding='utf-8')
        self.assertEqual(tcshort.add('x-2', str(path)), 'v1.2')
        self.assertEqual(tcshort.parse(path.read_text()), [('x-1', 'v1.1'), ('x-2', 'v1.2')])
        with self.assertRaises(tcshort.ListError):
            tcshort.add('x-2', str(path))
        with self.assertRaises(tcshort.ListError):
            tcshort.add('bad id', str(path))
        self.assertEqual(tcshort.main(['tcshort.py', 'show', 'x-3', '--list', str(path)]), 0)

    def test_where_a_slots_number_comes_from(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        table = [('b-1', 'v1.1'), ('b-2', 'v1.2')]
        self.assertEqual(tcshort.of_folder(str(folder), 'b-2', table), 'v1.2', 'the image\'s list')
        self.assertEqual(tcshort.of_folder(str(folder), 'b-3', table), '', 'not known')
        self.assertEqual(tcshort.of_folder(str(folder), 'b-3', table, own=True), 'v1.3 test', 'what runs here')
        (folder / 'short-version').write_text('v1.3 test\n')
        self.assertEqual(tcshort.of_folder(str(folder), 'b-3', table), 'v1.3 test', 'the build\'s stamp')
        (folder / 'latest.json').write_text(json.dumps({'version': 'b-3', 'files': {}, 'short': 'v1.3'}))
        self.assertEqual(tcshort.of_folder(str(folder), 'b-3', table), 'v1.3', 'the signed list first')
        (folder / 'latest.json').write_text(json.dumps({'version': 'b-9', 'short': 'v1.9'}))
        self.assertEqual(tcshort.of_folder(str(folder), 'b-3', table), 'v1.3 test', 'a list for another version')
        (folder / 'short-version').write_text('20261220-ff8daed')
        self.assertEqual(tcshort.of_folder(str(folder), 'b-3', table), '', 'never a build ID on the screen')

    def test_the_signed_list_carries_the_number(self):
        sys.path.insert(0, str(MODULE))
        import stick_manifest
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        for version in ('20261219-635a278', '20261220-ff8daed'):
            (folder / version).mkdir()
            for name in ('vmlinuz', 'initrd.img', 'filesystem.squashfs'):
                (folder / version / name).write_bytes(b'x')
        self.assertEqual(stick_manifest.manifest(folder, '20261219-635a278')['short'], 'v1.12')
        test = tcshort.next_test(tcshort.load(MODULE / 'versions.txt'))
        self.assertEqual(stick_manifest.manifest(folder, '20261220-ff8daed')['short'], test)

    def test_a_release_list_carries_a_published_number_or_is_refused(self):
        # Owner, 21 December 2026 ("the version-name fix: in next build"): 20261220-02b4f65's list was signed before its
        # line was in versions.txt, so every PC showed "v1.13 test". The release step adds the line first (tcshort.py
        # add), signs with --release, and checks the signed list with --check-short.
        sys.path.insert(0, str(MODULE))
        import stick_manifest
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        version = '20261299-abcdef0'
        (folder / version).mkdir()
        for name in ('vmlinuz', 'initrd.img', 'filesystem.squashfs'):
            (folder / version / name).write_bytes(b'x')
        versions = folder / 'versions.txt'
        versions.write_text((MODULE / 'versions.txt').read_text(encoding='utf-8'), encoding='utf-8')
        out = ['--out', str(folder), '--version', version, '--no-chunks', '--versions', str(versions)]
        with contextlib.redirect_stderr(None), contextlib.redirect_stdout(None):
            self.assertEqual(stick_manifest.main(out + ['--release']), 1, 'not in the list: refused')
        self.assertFalse((folder / 'latest.json').exists(), 'nothing written')
        with contextlib.redirect_stdout(None):
            self.assertEqual(stick_manifest.main(out), 0)          # a test list: "v1.N test"
        check = ['--out', str(folder), '--version', version, '--check-short', str(folder)]
        with contextlib.redirect_stderr(None), contextlib.redirect_stdout(None):
            self.assertEqual(stick_manifest.main(check), 1, 'a test number is refused')
        short = tcshort.add(version, str(versions))
        with contextlib.redirect_stdout(None):
            self.assertEqual(stick_manifest.main(out + ['--release']), 0)
        self.assertEqual(json.loads((folder / 'latest.json').read_text())['short'], short)
        with contextlib.redirect_stdout(None):
            self.assertEqual(stick_manifest.main(check), 0)
            self.assertEqual(stick_manifest.main(check + ['--versions', str(versions)]), 0)
        problems = stick_manifest.short_problems
        self.assertEqual(problems({'version': version, 'short': short}, version), [])
        self.assertTrue(problems({'version': version}, version), 'no "short" at all')
        self.assertTrue(problems({'version': version, 'short': ''}, version))
        self.assertTrue(problems({'version': version, 'short': short + ' test'}, version))
        self.assertTrue(problems({'version': version, 'short': '20261299-abcdef0'}, version))
        self.assertTrue(problems({'version': 'other', 'short': short}, version), 'a list for another version')
        self.assertTrue(problems({'version': version, 'short': 'v1.1'}, version, str(versions)), 'not its number')
        self.assertTrue(problems([], version))

    def test_the_agreed_lines_with_numbers(self):
        both = dict(installed=SETUP, state={'slot': 'A', 'staged_ok': '1'}, mine_short='v1.12', theirs_short='v1.10',
                    others=[system('Windows')])
        self.assertEqual(self.texts(found(newer=True, **both)),
                         ['Thin client (from this stick) (v1.12)', 'Thin client (installed on this PC) (v1.10)',
                          'Windows', 'Check this PC', 'Update the installed thin client from this stick (v1.10 → v1.12)',
                          'Reset the installed thin client', 'Remove the installed thin client',
                          'Remove Windows (keep the thin client)', 'Make a new stick'])
        older = dict(both, mine_short='v1.10', theirs_short='v1.11', older=True, stick_state={'staged_ok': '1'})
        texts = self.texts(found(**older))
        self.assertEqual(texts[:2], ['Thin client (from this stick) (v1.10)',
                                     'Thin client (installed on this PC) (v1.11)'])
        self.assertIn('Update this stick from the installed thin client (v1.10 → v1.11)', texts)
        self.assertNotIn('Update the installed thin client from this stick', ' '.join(texts), 'never both')
        self.assertEqual(self.mod.lines(found(**older))[4][1], ('update-stick',))
        same = dict(both, mine_short='v1.11', theirs_short='v1.11')
        self.assertFalse([t for t in self.texts(found(**same)) if t.startswith('Update')], 'neither when the same')
        for stick_state in ({}, {'staged_ok': '1', 'trial': 'B'}):   # cannot finish it, or trying a version now
            self.assertFalse([t for t in self.texts(found(**dict(older, stick_state=stick_state)))
                              if t.startswith('Update')], stick_state)
        self.assertFalse([t for t in self.texts(found(**dict(older, theirs_short=''))) if t.startswith('Update')],
                         'the done text names the installed number')
        # a number that cannot be told is left out, brackets and all
        self.assertIn('Update the installed thin client from this stick',
                      self.texts(found(newer=True, **dict(both, theirs_short=''))))
        self.assertIn('Thin client (installed on this PC)', self.texts(found(newer=True, **dict(both, theirs_short=''))))

    def test_the_headings_and_the_lines_that_did_not_change(self):
        self.assertEqual(self.mod.heading_of(found('disk', mine_short='v1.11')),
                         'Started from: this PC (installed thin client) (v1.11)')
        self.assertEqual(self.mod.heading_of(found(mine_short='v1.12')), 'Started from: USB stick (v1.12)')
        self.assertEqual(self.mod.heading_of(found(mine_short='v1.13 test')), 'Started from: USB stick (v1.13 test)')
        self.assertEqual(self.mod.heading_of(found()), 'Started from: USB stick')
        self.assertEqual(self.texts(found('disk', mine_short='v1.11')),
                         ['Thin client', 'Reset this thin client', 'Make a new stick'])
        self.assertEqual(self.texts(found(mine_short='v1.12'))[0], 'Thin client (from this stick)',
                         'nothing installed: the agreed lines are unchanged')

    def test_what_runs_here(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        (root / 'live-b').mkdir()
        (root / 'live-b/version').write_text('20261219-635a278\n')
        (root / 'version').write_text('20261220-ff8daed\n')
        table = tcshort.load(MODULE / 'versions.txt')
        with mock.patch.object(self.mod, 'MEDIUM', str(root)), \
                mock.patch.object(self.mod, 'cmdline', lambda: 'boot=live tc_slot=A'):
            self.assertEqual(self.mod.own_short(table), tcshort.next_test(table), 'a stick running a test build')
        with mock.patch.object(self.mod, 'MEDIUM', str(root)), \
                mock.patch.object(self.mod, 'cmdline', lambda: 'tc_route=desktop tc_slot=B'):
            self.assertEqual(self.mod.own_short(table), 'v1.12', 'a desktop: its running slot folder')


class UpdateThisStick(unittest.TestCase):
    """P296 follow-up: "Update this stick from the installed thin client" when the stick is older."""

    def setUp(self):
        self.mod = load_menu()
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        medium = self.root / 'medium'
        medium.mkdir()
        (medium / 'version').write_text('v1\n')
        (medium / 'release-stick').write_text('release stick\n')
        self.verify = subprocess.CompletedProcess([], 0, 'verified v2\n', '')

        @contextlib.contextmanager
        def mounted(device, rw=False):
            folder = self.folder(device)
            folder.mkdir(parents=True, exist_ok=True)
            yield str(folder)
        real_run = self.mod.run

        def run(command, check=True):
            if command[0] == self.mod.VERIFY_SLOT:
                self.checked = command
                return self.verify
            return real_run(command, check)
        own = {'TC_A': '/dev/sdb2', 'TC_B': '/dev/sdb3', 'TC_DATA': '/dev/sdb4', 'TC_EFI': '/dev/sdb1'}
        for name, value in (('mounted', mounted), ('run', run), ('MEDIUM', str(medium)),
                            ('cmdline', lambda: 'boot=live tc_slot=A')):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(self.mod.tcown, 'own_partition', lambda label: own.get(label, ''))
        patch.start()
        self.addCleanup(patch.stop)
        real_exists = os.path.exists
        patch = mock.patch.object(self.mod.os.path, 'exists',
                                  lambda path: str(path).startswith('/dev/sdb') or real_exists(path))
        patch.start()
        self.addCleanup(patch.stop)
        data = self.folder('/dev/nvme0n1p5')
        (data / 'live-b').mkdir(parents=True)
        for name, blob in (('vmlinuz', b'k2'), ('initrd.img', b'i2'), ('filesystem.squashfs', b's2'),
                           ('latest.json', b'{}'), ('latest.json.sig', b'sig'), ('version', b'v2\n'),
                           ('short-version', b'v1.11\n')):
            (data / 'live-b' / name).write_bytes(blob)

    def folder(self, device):
        return self.root / 'parts' / device.strip('/').replace('/', '_')

    def facts(self, **kw):
        out = found(installed=SETUP, state={'slot': 'B', 'version_b': 'v2'}, older=True, mine_short='v1.10',
                    theirs_short='v1.11', stick_state={'slot': 'A', 'staged_ok': '1'})
        out.update(kw)
        return out

    def test_the_installed_version_goes_into_this_sticks_idle_slot_with_the_mark(self):
        self.assertTrue(self.mod.update_stick(self.facts()))
        slot = self.folder('/dev/sdb3')
        self.assertEqual((slot / 'live/filesystem.squashfs').read_bytes(), b's2', 'the stick\'s layout')
        self.assertEqual((slot / 'vmlinuz').read_bytes(), b'k2')
        self.assertEqual((slot / 'version').read_text(), 'v2\n')
        self.assertEqual((slot / 'short-version').read_text(), 'v1.11\n')
        self.assertTrue((slot / 'release-stick').exists(), 'a release stick stays one')
        self.assertEqual(self.checked[1:], ['check', str(slot), str(slot / 'live/filesystem.squashfs')])
        mark = json.loads((self.folder('/dev/sdb4') / 'update-staged.json').read_text())
        self.assertEqual((mark['version'], mark['slot']), ('v2', 'B'))
        self.assertEqual((self.folder('/dev/nvme0n1p5') / 'live-b/version').read_text(), 'v2\n', 'the PC untouched')

    def test_nothing_is_marked_when_it_does_not_work(self):
        self.verify = subprocess.CompletedProcess([], 3, 'refused a file does not match\n', '')
        self.assertFalse(self.mod.update_stick(self.facts()))
        self.verify = subprocess.CompletedProcess([], 0, 'verified v2\n', '')
        self.assertFalse(self.mod.update_stick(self.facts(older=False)), 'only when the installed one is newer')
        self.assertFalse(self.mod.update_stick(self.facts(stick_state={'slot': 'A'})), 'the stick must finish it')
        self.assertFalse(self.mod.update_stick(self.facts(stick_state={'slot': 'B', 'staged_ok': '1'})),
                         'the stick runs its good slot')
        self.assertFalse(self.mod.update_stick(self.facts(state={'slot': 'B', 'version_b': 'v3'})),
                         'the slot must hold the version its boot state names')
        self.assertFalse((self.folder('/dev/sdb4') / 'update-staged.json').exists())

    def test_the_screens(self):
        shown = []
        with mock.patch.object(self.mod, 'show', lambda heading, text: shown.append(text)), \
                mock.patch.object(self.mod, 'wait_enter', lambda heading, text: shown.append(text)), \
                mock.patch.object(self.mod, 'start_stick_next', lambda found: None), \
                mock.patch.object(self.mod.subprocess, 'run') as run:
            self.assertEqual(self.mod.act(self.facts(), ('update-stick',), 'h'), 0)
            self.assertEqual(shown, ["Updating this stick from the installed thin client… Don't remove the stick.",
                                     'Done. This stick now has v1.11, the same as this PC. Press Enter to restart.'])
            run.assert_called_with(['systemctl', 'reboot'])
            shown.clear()
            self.assertEqual(self.mod.act(self.facts(older=False), ('update-stick',), 'h'), 'back')
            self.assertEqual(shown[-1], 'The stick could not be updated. Nothing was changed. Press Enter to go back.')
