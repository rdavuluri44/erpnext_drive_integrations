"""P293 (owner, 17 December 2026): "Check PC compatibility to install Thin Client alongside your OS" in the stick's start menu. It checks the PC (disk controller and
mode, free space next to Windows, BitLocker, the start mode, Secure Boot, TPM, virtualization, the desks P281 would
give, Wi-Fi, a wired link, Bluetooth, the graphics outputs), shows only the agreed texts, keeps the full result on
the stick's TC_DATA for the support report, and on "All fine" goes straight on to the install screens in the same
start. Written with AI assistance (Claude Code)."""
import importlib.machinery
import importlib.util
import os
import re
import shutil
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
sys.path.insert(0, str(LIB))
import tcsdboot  # noqa: E402

GIB_MB = 1024


def load(name, module_name, cmdline_text='boot=live tc_mode=check\n'):
    sys.dont_write_bytecode = True   # never a compiled copy in the folder that is copied into the image
    folder = Path(tempfile.mkdtemp())
    (folder / 'cmdline').write_text(cmdline_text, encoding='utf-8')
    os.environ['THINCLIENT_CMDLINE'] = str(folder / 'cmdline')
    os.environ['THINCLIENT_SBIN'] = str(SBIN)
    os.environ['THINCLIENT_LIB'] = str(LIB)
    loader = importlib.machinery.SourceFileLoader(module_name, str(SBIN / name))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def plain(text):
    return re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', text)


def windows_disk(free_mb=60000, bitlocker=False):
    fs = 'BitLocker' if bitlocker else 'ntfs'
    return {'path': '/dev/nvme0n1', 'type': 'disk', 'size': 512 * 10 ** 9, 'model': 'NVMe Disk', 'pttype': 'gpt',
            'tran': 'nvme', 'ro': False, '_free': free_mb,
            'children': [{'path': '/dev/nvme0n1p1', 'parttype': 'c12a7328-f81f-11d2-ba4b-00a0c93ec93b', 'fstype': 'vfat'},
                         {'path': '/dev/nvme0n1p2', 'parttype': 'e3c9e316-0b5c-4db8-817d-f92df00215ae'},
                         {'path': '/dev/nvme0n1p3', 'fstype': fs}]}


STICK = {'path': '/dev/sda', 'type': 'disk', 'size': 16 * 10 ** 9, 'tran': 'usb', 'pttype': 'gpt',
         'children': [{'path': '/dev/sda1', 'label': 'TC_EFI'}, {'path': '/dev/sda2', 'label': 'TC_A'}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.mod = load('thinclient-check-pc', 'thinclient_check_pc')

    def facts(self, devices=None, uefi=True, storage=None, virt='on', mem=16 * GIB_MB, monitors=3, wifi=('wlan0',),
              wifi_no_driver=False, wired=(('enp1s0', False),), cores=4):
        devices = [STICK, windows_disk()] if devices is None else devices
        found, locked = self.mod.disks(devices, '/dev/sda', free=lambda path: next(
            d.get('_free', 0) for d in devices if d['path'] == path))
        return {'firmware': {'uefi': uefi, 'secure_boot': 'on' if uefi else '', 'tpm': '2.0'},
                'storage': storage or {'lines': ['AHCI'], 'rst': '', 'intel_raid': False},
                'virtualization': virt, 'memory_mb': mem, 'cores': cores,
                'graphics': {'outputs': ['eDP-1', 'HDMI-A-1', 'DP-1'][:monitors], 'connected': ['eDP-1'],
                             'monitors': monitors},
                'network': {'wifi': list(wifi), 'wifi_no_driver': wifi_no_driver, 'wired': list(wired),
                            'bluetooth': ['hci0']},
                'disks': found, 'bitlocker': locked, 'failed': []}

    def screen(self, facts):
        lines, choices = self.mod.screen_lines(self.mod.decide(facts))
        return [plain(line) for line in lines], choices


class TheAgreedTexts(Base):
    """The table of 17 December 2026 (P293), word for word."""

    def test_every_text_is_the_agreed_one(self):
        texts = {k: plain(v) for k, v in self.mod.TEXTS.items()}
        self.assertEqual(self.mod.MENU_TITLE, 'Check PC compatibility to install Thin Client alongside your OS')
        self.assertEqual(texts['checking'], 'Checking this PC… about one minute.')
        self.assertEqual(texts['fine'], 'This PC is ready. The thin client can be installed next to Windows.')
        self.assertNotIn('desks', texts, 'the desks line is not shown (owner, 18 December 2026)')
        self.assertNotIn('desk', texts)
        self.assertEqual(texts['stick'].format(reason='R'),
                         "This PC can run the thin client from the stick, but it can't be installed next to Windows "
                         'yet: R.')
        self.assertEqual(texts['cannot'].format(reason='R'), "This PC can't run the thin client: R.")
        self.assertEqual(texts['last'], 'The full result goes to your administrator once this PC is approved.')
        reasons = self.mod.REASONS
        self.assertEqual(reasons['rst'], 'the disk uses Intel RST: switch the storage mode to AHCI in the BIOS')
        self.assertEqual(reasons['space'].format(n=1, m=2), 'only 1 GB free next to Windows; it needs at least 2 GB')
        self.assertEqual(reasons['bitlocker'], 'BitLocker is on: turn it off first, or have the recovery key ready')
        self.assertEqual(reasons['wifi'],
                         "no Wi-Fi driver for this PC's Wi-Fi: use a network cable or a USB Wi-Fi adapter")
        self.assertEqual(reasons['network'], 'no network found')
        self.assertNotIn('virt-off', reasons, 'replaced by the line on every result screen (18 December 2026)')

    def test_the_reasons_agreed_on_18_december(self):
        reasons = self.mod.REASONS
        self.assertEqual(reasons['bios'], 'it starts the old way (BIOS): switch it to UEFI in the BIOS')
        self.assertEqual(reasons['layout'], "Windows' disk is not set up the UEFI way")
        self.assertEqual(self.mod.NOTES['virt-off'],
                         "Virtualization is switched off in this PC's BIOS. Switch it on to run more than one desk.")
        self.assertFalse(hasattr(self.mod, 'PROPOSED'), 'no proposal left')
        source = (SBIN / 'thinclient-check-pc').read_text(encoding='utf-8')
        self.assertNotIn('PROPOSED', source)
        # the owner, 18 December 2026: no suggestion to erase Windows or to run the thin client only, anywhere
        for text in list(self.mod.TEXTS.values()) + list(self.mod.REASONS.values()) + list(self.mod.NOTES.values()):
            for never in ('Erase', 'erase', 'thin client only', 'remove Windows', 'Remove Windows'):
                self.assertNotIn(never, text)

    def test_the_menu_line_is_on_the_stick_only(self):
        # P296 (owner, 18 December 2026): "Check this PC", a line of our own start menu on a stick, run in that start
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_thinclient_menu as menu_tests
        menu = menu_tests.load_menu()
        for facts in (menu_tests.found(), menu_tests.found(installed=menu_tests.SETUP), menu_tests.found(uefi=False)):
            self.assertIn(('Check this PC', ('tool', 'check')), menu.lines(facts))
        self.assertNotIn('Check this PC', [t for t, _ in menu.lines(menu_tests.found('disk'))])
        texts = [t for t, _ in menu.lines(menu_tests.found())]
        self.assertLess(texts.index('Check this PC'), texts.index('Install the thin client on this PC'))
        entries = tcsdboot.stick_entries({'slot': 'A'}, {'A': 'boot=live'}, 'Thin Client')
        self.assertNotIn('tc_mode=check', ''.join(t for _, t in entries.values()))
        self.assertNotIn('tc_mode=check', (MODULE / 'templates/stick-grub.cfg').read_text(encoding='utf-8'))

    def test_only_the_install_program_runs_in_check_mode(self):
        service = (UNITS / 'thinclient-install.service').read_text(encoding='utf-8')
        self.assertIn('ConditionKernelCommandLine=|tc_mode=check', service)
        for path in (p for p in UNITS.iterdir() if p.is_file()):
            text = path.read_text(encoding='utf-8')
            if 'ConditionKernelCommandLine=!tc_mode=makestick' in text:
                self.assertIn('ConditionKernelCommandLine=!tc_mode=check', text, path.name)
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('"$root/usr/local/sbin/thinclient-check-pc"', custom)


class TheResult(Base):
    def test_all_fine_offers_the_install_without_a_desks_line(self):
        # owner, 18 December 2026: "It can run N desks." is not shown ("its not a decision nor a commitment"); the count
        # stays in the full result for the administrator
        lines, choices = self.screen(self.facts())
        self.assertEqual(lines, ['This PC is ready. The thin client can be installed next to Windows.',
                                 'The full result goes to your administrator once this PC is approved.'])
        self.assertFalse(any('desk' in line.lower() and 'virtualization' not in line.lower() for line in lines))
        facts = self.facts()
        self.assertIn('desks it could run (the full result only): 2',
                      self.mod.full_text(facts, self.mod.decide(facts), sections=False).decode())
        self.assertEqual(choices, 'I: Install next to Windows · Enter: restart')

    def test_desks_follow_p281_s_rules(self):
        decide = self.mod.decide
        self.assertEqual(decide(self.facts(monitors=1))['desks'], 1, 'capped by the monitors at once')
        self.assertEqual(decide(self.facts(mem=4 * GIB_MB))['desks'], 1, 'under 8 GB')
        self.assertEqual(decide(self.facts(mem=7600))['desks'], 1, 'desk 2 from 16 GB (owner, 21 December 2026)')
        self.assertEqual(decide(self.facts(mem=15200))['desks'], 2, 'a PC sold as 16 GB shows a little less')
        self.assertEqual(decide(self.facts(virt='none'))['desks'], 1)
        self.assertEqual(decide(self.facts(cores=2))['desks'], 1, 'under 4 processor cores (owner, 19 December 2026)')
        self.assertEqual(self.mod.decide(self.facts(virt='off'))['verdict'], 'fine', 'informational only')

    def test_virtualization_switched_off_is_said_on_every_result_screen(self):
        # owner, 18 December 2026 ("the user should be guided to switch on virtualization in bios if its set to off";
        # the line agreed the same day): on every result; nothing when the processor has no virtualization at all
        line = "Virtualization is switched off in this PC's BIOS. Switch it on to run more than one desk."
        last = 'The full result goes to your administrator once this PC is approved.'
        cases = {'fine': self.facts(virt='off'),
                 'stick': self.facts(virt='off', devices=[STICK, windows_disk(free_mb=1500)]),
                 'nodisk': self.facts(virt='off', devices=[STICK]),
                 'cannot': self.facts(virt='off', wifi=(), wired=())}
        for verdict, facts in cases.items():
            self.assertEqual(self.mod.decide(facts)['verdict'], verdict)
            lines, _ = self.screen(facts)
            self.assertEqual(lines[-2:], [line, last], verdict)
            self.assertEqual(lines.count(line), 1, verdict)
        lines, _ = self.screen(self.facts(virt='off'))
        self.assertEqual(lines, ['This PC is ready. The thin client can be installed next to Windows.', line, last])
        for verdict, facts in cases.items():
            facts = dict(facts, virtualization='none')
            lines, _ = self.screen(facts)
            self.assertNotIn(line, lines, verdict)
            on = dict(facts, virtualization='on')
            self.assertNotIn(line, self.screen(on)[0], verdict)

    def test_no_room_next_to_windows_is_stick_only_with_the_sizes(self):
        lines, choices = self.screen(self.facts(devices=[STICK, windows_disk(free_mb=1500)]))
        self.assertEqual(lines[0], "This PC can run the thin client from the stick, but it can't be installed next to "
                                   'Windows yet: only 1.5 GB free next to Windows; it needs at least 2.2 GB.')
        self.assertEqual(lines[-1], 'The full result goes to your administrator once this PC is approved.')
        self.assertEqual(choices, 'Enter: restart', 'no install offered')

    def test_bitlocker_is_stick_only_and_the_space_is_told_too(self):
        lines, _ = self.screen(self.facts(devices=[STICK, windows_disk(bitlocker=True)]))
        self.assertIn('yet: BitLocker is on: turn it off first, or have the recovery key ready.', lines[0])
        lines, _ = self.screen(self.facts(devices=[STICK, windows_disk(free_mb=0, bitlocker=True)]))
        self.assertIn('BitLocker is on: turn it off first, or have the recovery key ready; only 0 GB free next to '
                      'Windows; it needs at least 2.2 GB.', lines[0])

    def test_intel_rst_remapping_and_vmd(self):
        remap = self.mod.storage([('0000:00:17.0', '8086', '282a', '010400', 'ahci')],
                                 'ahci 0000:00:17.0: Found 1 remapped NVMe devices.')
        self.assertIn('remapping', remap['rst'])
        self.assertTrue(remap['intel_raid'])
        lines, choices = self.screen(self.facts(devices=[STICK], storage=remap))
        self.assertEqual(lines[0], "This PC can run the thin client from the stick, but it can't be installed next to "
                                   'Windows yet: the disk uses Intel RST: switch the storage mode to AHCI in the BIOS.')
        self.assertEqual(choices, 'Enter: restart')
        vmd_alone = self.mod.storage([('10000:e0:17.0', '8086', '9a0b', '010400', '')], '')
        self.assertIn('VMD', vmd_alone['rst'])
        vmd_driven = self.mod.storage([('10000:e0:17.0', '8086', '9a0b', '010400', 'vmd')], '')
        self.assertEqual(vmd_driven['rst'], '', 'P270: the vmd driver shows the disks')
        self.assertEqual(self.mod.decide(self.facts(storage=vmd_driven))['verdict'], 'fine')
        raid_sata = self.mod.storage([('0000:00:17.0', '8086', '2822', '010400', 'ahci')], '')
        self.assertEqual(self.mod.decide(self.facts(storage=raid_sata))['verdict'], 'fine',
                         'RAID mode with its SATA disk seen and room on it: installable')
        self.assertIn('rst', self.mod.decide(self.facts(devices=[STICK], storage=raid_sata))['reasons'])

    def test_no_network_cannot_run(self):
        lines, choices = self.screen(self.facts(wifi=(), wifi_no_driver=True))
        self.assertEqual(lines[0], "This PC can't run the thin client: no Wi-Fi driver for this PC's Wi-Fi: use a network "
                                   'cable or a USB Wi-Fi adapter.')
        self.assertEqual(choices, 'Enter: restart')
        lines, _ = self.screen(self.facts(wifi=(), wired=()))
        self.assertEqual(lines[0], "This PC can't run the thin client: no network found.")
        self.assertEqual(self.mod.decide(self.facts(wifi=(), wifi_no_driver=True, wired=(('eno1', True),)))['verdict'],
                         'fine', 'a cable in is enough')

    def test_the_bios_and_layout_reasons(self):
        self.assertEqual(self.mod.decide(self.facts(uefi=False))['reasons'], ['bios'])
        mbr = dict(windows_disk(), pttype='dos')
        self.assertEqual(self.mod.decide(self.facts(devices=[STICK, mbr]))['reasons'], ['layout'])

    def test_no_disk_has_its_own_agreed_screen(self):
        """Owner, 18 December 2026: replaces the Stick only text with "no disk was found inside it"."""
        result = self.mod.decide(self.facts(devices=[STICK]))
        self.assertEqual((result['verdict'], result['reasons']), ('nodisk', ['no-disk']))
        lines, choices = self.screen(self.facts(devices=[STICK]))
        self.assertEqual(lines, ['No disk was found inside it. This PC can run the thin client from the stick however, '
                                 'installing on a hard disk will give you advantage of running multiple desks. Contact '
                                 'your Administrator.',
                                 'The full result goes to your administrator once this PC is approved.'])
        self.assertEqual(choices, 'Enter: restart')
        # with no disk, a BIOS start says the same screen; the BIOS reason goes to the full result
        both = self.mod.decide(self.facts(devices=[STICK], uefi=False))
        self.assertEqual((both['verdict'], both['reasons']), ('nodisk', ['bios', 'no-disk']))
        # disks behind Intel RST say the RST reason instead
        rst = {'lines': [], 'rst': 'Intel RST remapping', 'intel_raid': True}
        self.assertEqual(self.mod.decide(self.facts(devices=[STICK], storage=rst))['verdict'], 'stick')
        code, out = TheScreen.run_show(self, 'nodisk', ['i', ''])
        self.assertEqual(code, 0, 'no install from the no-disk result')

    def test_a_blank_second_disk_is_installable(self):
        blank = {'path': '/dev/sdb', 'type': 'disk', 'size': 256 * 10 ** 9, 'model': 'SSD', 'children': []}
        self.assertEqual(self.mod.decide(self.facts(devices=[STICK, windows_disk(free_mb=0), blank]))['verdict'], 'fine')

    def test_the_full_result_says_everything(self):
        facts = self.facts(devices=[STICK, windows_disk(free_mb=1500)])
        text = self.mod.full_text(facts, self.mod.decide(facts), sections=False).decode()
        for part in ('result: stick; reasons: space', 'Secure Boot on; TPM: 2.0', 'virtualization: on',
                     'desks it could run (the full result only): 2', 'graphics outputs: eDP-1, HDMI-A-1, DP-1', 'Wi-Fi: wlan0',
                     'wired: enp1s0 cable out', 'Bluetooth: hci0', '/dev/nvme0n1', '1500 MB unallocated',
                     'shown: This PC can run the thin client from the stick'):
            self.assertIn(part, text)


class TheScreen(Base):
    def run_show(self, verdict, answers):
        answers = list(answers)
        out = []
        result = {'verdict': verdict, 'reasons': ['network'] if verdict not in ('fine', 'nodisk') else [], 'values': {},
                  'desks': 2,
                  'note': ''}
        with mock.patch.object(self.mod, 'ask', lambda prompt: (out.append(prompt), answers.pop(0))[1]), \
                mock.patch.object(self.mod, 'say', lambda text='': out.append(text)):
            return self.mod.show(result), out

    def test_install_is_chosen_only_on_all_fine(self):
        self.assertEqual(self.run_show('fine', ['i'])[0], self.mod.INSTALL_CHOSEN)
        self.assertEqual(self.run_show('fine', ['I'])[0], self.mod.INSTALL_CHOSEN)
        self.assertEqual(self.run_show('fine', [''])[0], 0)
        code, out = self.run_show('stick', ['i', 'x', ''])
        self.assertEqual(code, 0, 'no install from a stick-only result')
        self.assertNotIn('Install', ''.join(out))

    def test_the_check_shows_its_line_and_keeps_the_result(self):
        kept = []
        facts = self.facts()
        with mock.patch.object(self.mod, 'collect', return_value=facts), \
                mock.patch.object(self.mod, 'full_text', return_value=b'full'), \
                mock.patch.object(self.mod, 'keep', lambda text, line: kept.append((text, line))), \
                mock.patch.object(self.mod, 'show', return_value=0), \
                mock.patch.object(self.mod, 'say') as said:
            self.assertEqual(self.mod.main(), 0)
        self.assertIn('Checking this PC… about one minute.', said.call_args_list[0][0][0])
        self.assertEqual(kept[0][0], b'full')
        self.assertIn('fine: -; desks 2', kept[0][1])

    def test_a_check_that_breaks_gives_a_cautious_value_and_is_named(self):
        with mock.patch.object(self.mod, 'firmware', side_effect=OSError('x')), \
                mock.patch.object(self.mod, 'storage', return_value={'lines': [], 'rst': '', 'intel_raid': False}), \
                mock.patch.object(self.mod, 'virtualization', return_value='on'), \
                mock.patch.object(self.mod, 'memory_mb', return_value=8192), \
                mock.patch.object(self.mod, 'graphics', return_value={'outputs': [], 'connected': [], 'monitors': 1}), \
                mock.patch.object(self.mod, 'network', side_effect=ValueError('y')), \
                mock.patch.object(self.mod, 'disks', return_value=([], False)):
            facts = self.mod.collect()
        self.assertEqual(len(facts['failed']), 2)
        self.assertEqual(self.mod.decide(facts)['verdict'], 'cannot', 'no network known: never "ready"')


class TheReport(unittest.TestCase):
    def test_the_support_report_carries_the_result(self):
        text = (SBIN / 'thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("CHECK_PC = 'check-pc.txt'", text)
        self.assertIn("CHECK_PC_LOG = 'check-pc.log'", text)
        self.assertIn('== Check PC compatibility to install Thin Client alongside your OS', text)
        mod = load('thinclient-check-pc', 'thinclient_check_pc_names')
        self.assertEqual((mod.RESULT, mod.LOG), ('check-pc.txt', 'check-pc.log'))


class TheHandOver(unittest.TestCase):
    """thinclient-install runs the check; "Install next to Windows" goes on to the install screens in the same start."""

    def setUp(self):
        self.mod = load('thinclient-install', 'thinclient_install_check')
        self.calls, self.restarts = [], []
        self.addCleanup(shutil.rmtree, tempfile.mkdtemp(), True)

    def main(self, code):
        def fake_run(command, *a, **k):
            self.calls.append(command)
            return mock.Mock(returncode=code)
        with mock.patch.object(self.mod.subprocess, 'run', fake_run), \
                mock.patch.object(self.mod, 'restart_after', lambda medium, menu=False: self.restarts.append(medium)), \
                mock.patch.object(self.mod, 'block_devices', side_effect=RuntimeError('the install screens')), \
                mock.patch.object(self.mod, 'medium_disk', return_value='/dev/sda'), \
                mock.patch.object(self.mod, 'ask', return_value=''), \
                mock.patch.object(self.mod, 'say') as said:
            result = self.mod.main()
        return result, ' '.join(str(c[0][0]) for c in said.call_args_list if c[0])

    def test_restart_after_the_check(self):
        self.assertEqual(self.mod.mode(), 'check')
        result, shown = self.main(0)
        self.assertEqual(result, 0)
        self.assertEqual(self.calls, [[self.mod.CHECK_PC]])
        self.assertEqual(self.restarts, [None], 'the stick stays in: the PC starts the thin client')
        self.assertNotIn('Install the thin client', shown)

    def test_install_next_to_windows_goes_on_to_the_install_screens(self):
        result, shown = self.main(self.mod.CHECK_INSTALL)
        self.assertEqual(self.calls[0], [self.mod.CHECK_PC])
        self.assertIn('Install the thin client on this PC', shown, 'the agreed install screens follow')
        self.assertIn('the install screens', shown, 'do_install\'s path ran (block_devices was asked)')


class VirtualizationIsTheHostsCheck(Base):
    """19 December 2026: thinclient-check-pc and thinclient-host mode ask the same check (tchost.kvm_present: the
    module loaded, a bounded wait), so the two cannot disagree about one PC."""

    def test_the_same_check_as_the_mode(self):
        virt = self.mod.virtualization
        self.assertIsNotNone(self.mod.tchost)
        with mock.patch.object(self.mod.tchost, 'kvm_present', return_value=True) as present:
            self.assertEqual(virt('flags : fpu vmx', kvm=False, kernel=''), 'on', '/dev/kvm came after the module loaded')
            self.assertEqual(present.call_args[0], ('flags : fpu vmx',))
        with mock.patch.object(self.mod.tchost, 'kvm_present', return_value=False) as present:
            self.assertEqual(virt('flags : fpu svm', kvm=False, kernel=''), 'off', 'the processor has it: switched off')
            self.assertEqual(present.call_count, 1)
            self.assertEqual(virt('flags : fpu sse2', kvm=False, kernel=''), 'none')
            self.assertEqual(virt('flags : fpu vmx', kvm=True, kernel=''), 'on')
            self.assertEqual(virt('flags : fpu vmx', kvm=False, kernel='', load=False), 'off')
            self.assertEqual(present.call_count, 1, 'asked only when the processor has the flag and /dev/kvm is missing')


if __name__ == '__main__':
    unittest.main()
