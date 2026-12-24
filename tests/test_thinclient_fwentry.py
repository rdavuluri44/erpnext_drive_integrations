"""The PC's firmware boot entry is named "Thin Client" (owner, 15 December 2026: "its not <company> until its
enrolled"; replaces P206's brand-named entry). tcfwentry is used for real against a fake efibootmgr that keeps the
entries and the boot order as the firmware does; thinclient-stick's once-only step with its grubenv. Written with AI
assistance (Claude)."""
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
MODULE = ROOT / 'integrations/thinclient'
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcfwentry  # noqa: E402
import tcsdboot  # noqa: E402

ESP = '0f3c1a2b-0000-4000-8000-00000000000a'
WIN_ESP = '0f3c1a2b-0000-4000-8000-00000000000b'
STICKISH = '0f3c1a2b-0000-4000-8000-00000000000c'
BCD = '57494e444f5753000100000088000000780000004200430044004f0042004a004500430054003d007b00'


class Firmware:
    """The firmware's entries and BootOrder, changed only through efibootmgr's arguments."""

    def __init__(self, entries, order):
        self.entries = dict(entries)   # num -> (label, uuid, part, path, data)
        self.order = list(order)
        self.calls = []

    def text(self, verbose):
        lines = ['BootCurrent: 0003', 'BootOrder: ' + ','.join(self.order)]
        for num, (label, uuid, part, path, data) in sorted(self.entries.items()):
            if verbose:
                lines.append(f'Boot{num}* {label}\tHD({part},GPT,{uuid},0x800,0x82000)/File({path}){data}')
            else:
                lines.append(f'Boot{num}* {label}')
        return '\n'.join(lines) + '\n'

    def __call__(self, args):
        self.calls.append(list(args))
        if '-c' in args:
            num = f'{max(int(n, 16) for n in self.entries) + 1:04X}'
            part = args[args.index('-p') + 1]
            uuid = {'/dev/vda': ESP, '/dev/vdb': STICKISH}[args[args.index('-d') + 1]]
            self.entries[num] = (args[args.index('-L') + 1], uuid, part, args[args.index('-l') + 1], '')
            self.order.insert(0, num)   # efibootmgr -c puts a new entry first
            return ''
        if '-o' in args:
            self.order = args[args.index('-o') + 1].split(',')
            return ''
        if '-B' in args:
            num = args[args.index('-b') + 1]
            del self.entries[num]
            self.order = [n for n in self.order if n != num]
            return ''
        return self.text('-v' in args)


def disk_of(uuid):
    return {ESP: '/dev/vda', STICKISH: '/dev/vdb'}.get(uuid, '')


def label_of(uuid):
    return {STICKISH: 'TC_EFI', WIN_ESP: 'SYSTEM'}.get(uuid, '')


class Relabel(unittest.TestCase):
    def test_a_brand_named_entry_becomes_thin_client_in_the_same_place(self):
        fw = Firmware({'0000': ('Windows Boot Manager', WIN_ESP, '1', r'\EFI\Microsoft\Boot\bootmgfw.efi', BCD),
                       '0001': ('UiApp', WIN_ESP, '1', r'\EFI\BOOT\BOOTX64.EFI', ''),
                       '0003': ('Universal Client', ESP, '1', r'\EFI\thinclient\shimx64.efi', '')},
                      ['0001', '0003', '0000'])
        done = tcfwentry.relabel(fw, disk_of, label_of, log=lambda text: None)
        self.assertEqual(done['renamed'], [('0003', '0004')])
        self.assertEqual(fw.order, ['0001', '0004', '0000'], 'the same place in the order')
        ours = [n for n, e in fw.entries.items() if e[3] == r'\EFI\thinclient\shimx64.efi']
        self.assertEqual(ours, ['0004'], 'one entry, the old one gone')
        self.assertEqual(fw.entries['0004'][:4], ('Thin Client', ESP, '1', r'\EFI\thinclient\shimx64.efi'))
        self.assertEqual(fw.entries['0000'][0], 'Windows Boot Manager', 'others untouched')
        self.assertEqual(fw.entries['0001'][0], 'UiApp', "another disk's fallback loader is not ours")
        create = next(c for c in fw.calls if '-c' in c)
        self.assertEqual(create, ['-q', '-c', '-d', '/dev/vda', '-p', '1', '-L', 'Thin Client', '-l',
                                  r'\EFI\thinclient\shimx64.efi'])
        self.assertLess(fw.calls.index(create), fw.calls.index(['-q', '-b', '0003', '-B']), 'made before deleted')

    def test_a_second_run_changes_nothing(self):
        fw = Firmware({'0003': ('Thin Client', ESP, '1', r'\EFI\thinclient\shimx64.efi', '')}, ['0003'])
        self.assertEqual(tcfwentry.relabel(fw, disk_of, label_of, log=lambda text: None)['renamed'], [])
        self.assertEqual([c for c in fw.calls if c[:1] == ['-q']], [])

    def test_an_entry_windows_manages_is_left_and_reported(self):
        fw = Firmware({'0005': ('Acme', ESP, '1', r'\EFI\thinclient\shimx64.efi', BCD)}, ['0005'])
        done = tcfwentry.relabel(fw, disk_of, label_of, log=lambda text: None)
        self.assertEqual((done['renamed'], done['windows']), ([], ['0005']))
        self.assertEqual(fw.entries['0005'][0], 'Acme')
        dotted = 'WINDOWS.........x...B.C.D.O.B.J.E.C.T.=.{9dea862c-5cdd-4e70-acc1-f32b344d4795}'
        fw = Firmware({'0005': ('Acme', ESP, '1', r'\EFI\thinclient\shimx64.efi', dotted)}, ['0005'])
        self.assertEqual(tcfwentry.relabel(fw, disk_of, label_of, log=lambda text: None)['windows'], ['0005'])

    def test_an_erased_pcs_entry_on_tc_efi_is_ours(self):
        fw = Firmware({'0002': ('Unformat', STICKISH, '1', r'\EFI\BOOT\BOOTX64.EFI', '')}, ['0002'])
        done = tcfwentry.relabel(fw, disk_of, label_of, log=lambda text: None)
        self.assertEqual(done['renamed'], [('0002', '0003')])
        self.assertEqual(fw.order, ['0003'])

    def test_an_entry_on_a_disk_that_is_not_here_is_left(self):
        gone = '0f3c1a2b-0000-4000-8000-0000000000ff'
        fw = Firmware({'0007': ('Unformat', gone, '1', r'\EFI\thinclient\shimx64.efi', '')}, ['0007'])
        self.assertEqual(tcfwentry.relabel(fw, disk_of, label_of, log=lambda text: None)['missing'], ['0007'])
        self.assertIn('0007', fw.entries)

    def test_efibootmgrs_two_ways_of_writing_the_path(self):
        new = 'Boot0004* Unformat\tHD(1,GPT,' + ESP + r',0x800,0x82000)/\EFI\thinclient\shimx64.efi'
        old = 'Boot0004* Unformat\tHD(1,GPT,' + ESP + r',0x800,0x82000)/File(\EFI\thinclient\shimx64.efi)'
        for line in (new, old):
            self.assertEqual(tcfwentry.parse(line)[0]['path'], r'\EFI\thinclient\shimx64.efi')
        self.assertEqual(tcfwentry.BOOT_NAME, tcsdboot.BOOT_NAME)


class OnceAfterAGoodStart(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(__import__('shutil').rmtree, tmp, True)
        self.efi = Path(tmp, 'efi')
        (self.efi / 'EFI/debian').mkdir(parents=True)
        self.efivars = Path(tmp, 'efivars')
        self.efivars.mkdir()
        cmdline = Path(tmp, 'cmdline')
        cmdline.write_text('boot=live tc_slot=A tc_route=desktop tc_data=1A2B-3C4D\n')
        env = {'THINCLIENT_CMDLINE': str(cmdline), 'THINCLIENT_EFIVARS': str(self.efivars)}
        with mock.patch.dict(os.environ, env):
            loader = importlib.machinery.SourceFileLoader('thinclient_stick_fw',
                                                          str(MODULE / 'rootfs/usr/local/sbin/thinclient-stick'))
            spec = importlib.util.spec_from_loader(loader.name, loader)
            self.mod = importlib.util.module_from_spec(spec)
            loader.exec_module(self.mod)
        import contextlib

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.efi)

        @contextlib.contextmanager
        def boot_esp():
            yield str(self.efi), 'desktop'
        for p in (mock.patch.object(self.mod, 'mounted', mounted), mock.patch.object(self.mod, 'boot_esp', boot_esp),
                  mock.patch.object(self.mod, 'state_label', lambda: 'TC_DATA')):
            p.start()
            self.addCleanup(p.stop)
        self.mod.write_state(self.mod.state_path(str(self.efi)), {'slot': 'A'})

    def test_it_runs_once_and_the_records_entry_follows(self):
        record = self.efi / self.mod.RECORD_ON_ESP
        record.parent.mkdir(parents=True)
        record.write_text(json.dumps({'entry': '0003', 'stage': 'done'}))
        with mock.patch.object(self.mod.tcfwentry, 'relabel',
                               return_value={'renamed': [('0003', '0004')], 'windows': [], 'missing': []}) as relabel:
            self.mod.firmware_name()
            self.mod.firmware_name()
        self.assertEqual(relabel.call_count, 1, 'once')
        self.assertEqual(json.loads(record.read_text())['entry'], '0004')
        self.assertEqual(self.mod.read_state(self.mod.state_path(str(self.efi))).get('fw_name'), '1')

    def test_a_pc_started_the_bios_way_only_notes_it(self):
        self.efivars.rmdir()
        with mock.patch.object(self.mod.tcfwentry, 'relabel', side_effect=AssertionError('no firmware entries')):
            self.mod.firmware_name()
        self.assertEqual(self.mod.read_state(self.mod.state_path(str(self.efi))).get('fw_name'), '1')

    def test_a_failure_is_tried_again_at_the_next_good_start(self):
        with mock.patch.object(self.mod.tcfwentry, 'relabel', side_effect=RuntimeError('efibootmgr')):
            with self.assertRaises(RuntimeError):
                self.mod.firmware_name()
        self.assertIsNone(self.mod.read_state(self.mod.state_path(str(self.efi))).get('fw_name'))

    def test_the_good_mark_calls_it_and_slots_name_the_lines_thin_client(self):
        text = (MODULE / 'rootfs/usr/local/sbin/thinclient-stick').read_text(encoding='utf-8')
        good = text[text.index('def good():'):text.index('def ', text.index('def good():') + 10)]
        self.assertIn('firmware_name()', good)
        self.assertIn('tcsdboot.BOOT_NAME', text[text.index('def slot_info('):text.index('def copy_slot_files(')])


if __name__ == '__main__':
    unittest.main()
