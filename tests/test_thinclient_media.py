"""Each PC reports which sound and camera devices it found and whether a driver took them (owner, 22 December 2026:
"go as recommended"; built 24 December 2026): tcmedia's lines, in the support report and tc-diag's "media" section.
For support only: nothing is shown on the PC's screen."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
sys.path.insert(0, str(MODULE / 'rootfs/usr/local/lib/thinclient'))
import tcmedia  # noqa: E402

REPORT = MODULE / 'rootfs/usr/local/sbin/thinclient-support-report'


def put(base, name, values, driver=None):
    here = Path(base, name)
    here.mkdir(parents=True, exist_ok=True)
    for key, value in values.items():
        (here / key).write_text(value + '\n', encoding='utf-8')
    if driver:
        target = Path(base).parent.parent / 'drivers' / driver
        target.mkdir(parents=True, exist_ok=True)
        os.symlink(target, here / 'driver')
    return here


@unittest.skipIf(os.name == 'nt', 'sysfs names hold colons and the drivers are links: Linux only (CI)')
class Devices(unittest.TestCase):
    def test_each_device_with_its_driver_and_what_the_kernel_made(self):
        with tempfile.TemporaryDirectory() as root:
            pci = os.path.join(root, 'bus/pci/devices')
            put(pci, '0000:00:1f.3', {'class': '0x040380', 'vendor': '0x8086', 'device': '0x51c8'}, 'snd_hda_intel')
            put(pci, '0000:00:05.0', {'class': '0x048000', 'vendor': '0x8086', 'device': '0x465d'})   # IPU, no driver
            put(pci, '0000:00:02.0', {'class': '0x030000', 'vendor': '0x8086', 'device': '0x46a8'}, 'i915')
            usb = os.path.join(root, 'bus/usb/devices')
            put(usb, '3-6', {'idVendor': '13d3', 'idProduct': '56ff', 'product': 'Integrated Camera',
                             'serial': 'SERIAL-SECRET'})
            put(usb, '3-6:1.0', {'bInterfaceClass': '0e'}, 'uvcvideo')
            put(usb, '3-6:1.1', {'bInterfaceClass': '0e'}, 'uvcvideo')
            put(usb, '1-2', {'idVendor': '0d8c', 'idProduct': '0014', 'product': 'USB Audio Device'})
            put(usb, '1-2:1.0', {'bInterfaceClass': '01'})
            put(usb, '1-2:1.3', {'bInterfaceClass': '03'}, 'usbhid')
            card = put(os.path.join(root, 'class/sound'), 'card0', {'id': 'PCH'})
            os.symlink(os.path.join(pci, '0000:00:1f.3'), card / 'device')
            cam = put(os.path.join(root, 'class/video4linux'), 'video0', {'name': 'Integrated Camera: Integrated C'})
            os.symlink(os.path.join(usb, '3-6:1.0'), cam / 'device')
            put(os.path.join(root, 'class/sound'), 'controlC0', {})
            text = tcmedia.devices_text(root)
        lines = text.splitlines()
        self.assertEqual(lines[0], 'summary: sound devices: 2 found, 1 WITHOUT A DRIVER; sound cards made: 1. '
                                   'camera devices: 1 found, all with a driver; cameras made: 1. '
                                   'other multimedia devices: 1 found, 1 WITHOUT A DRIVER.')
        self.assertIn('pci 0000:00:1f.3 8086:51c8: sound, driver snd_hda_intel', lines)
        self.assertIn('pci 0000:00:05.0 8086:465d: multimedia (often a built-in camera), driver (none)', lines)
        self.assertIn('usb 3-6 13d3:56ff "Integrated Camera": camera, driver uvcvideo', lines)
        self.assertIn('usb 1-2 0d8c:0014 "USB Audio Device": sound, driver (none)', lines)
        self.assertIn('sound card card0: PCH, driver snd_hda_intel', lines)
        self.assertIn('camera video0: Integrated Camera: Integrated C, driver uvcvideo', lines)
        self.assertNotIn('i915', text, 'only sound and camera devices')
        self.assertNotIn('usbhid', text)
        self.assertNotIn('SERIAL-SECRET', text, 'no serial number is read')


class Empty(unittest.TestCase):
    def test_a_pc_without_any(self):
        with tempfile.TemporaryDirectory() as root:
            text = tcmedia.devices_text(root)
        self.assertEqual(text.splitlines(), [
            'summary: sound devices: 0 found; sound cards made: 0. camera devices: 0 found; cameras made: 0.',
            'no sound or camera device found on the PCI or USB bus'])


class InTheReport(unittest.TestCase):
    def test_the_support_report_carries_it(self):
        text = REPORT.read_text(encoding='utf-8')
        self.assertIn('import tcmedia', text)
        self.assertIn("== Sound and camera devices (whether a driver took each) ==", text)
        self.assertIn('tcmedia.devices_text(SYS)', text)
        self.assertIn('tcmedia.KERNEL_LINES', text)

    def test_the_report_function(self):
        import importlib.machinery
        import importlib.util
        sys.dont_write_bytecode = True
        loader = importlib.machinery.SourceFileLoader('tc_support_report_media', str(REPORT))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        with mock.patch.object(mod.tcmedia, 'devices_text', return_value='summary: X'), \
                mock.patch.object(mod, 'run', return_value='kernel line\n'):
            self.assertEqual(mod.media_devices(), 'summary: X\n-- kernel lines --\nkernel line')


if __name__ == '__main__':
    unittest.main()
