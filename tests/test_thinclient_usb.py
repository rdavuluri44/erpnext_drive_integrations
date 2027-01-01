"""The USB block (P309; owner, 20 December 2026: "usb ports shouldn't work except printer, keyboard, mouse, wifi/bt
dongle. usb.sticks are specifically restricted"; "let digital signature keys (usb) work"): the rule by interface class
(allowed, blocked, vendor-specific with a network driver, switch-mode Wi-Fi, signature tokens), the stick the system
runs from, "Make a new stick" before sign-in, the desks (tchost passes no blocked class), the settings (defaults, limits,
left out of the signed file at their defaults), the report, the units and the udev rule. The image's own files are
imported for real; sysfs, /proc and the kernel's module lists are faked in a folder. The virtual-PC case is usb-block
(integrations/thinclient/testing). Written with AI assistance (Claude Code)."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
SBIN = RFS / 'usr/local/sbin'
UNITS = RFS / 'etc/systemd/system'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tchost  # noqa: E402
import tcsettings  # noqa: E402
import tcusb  # noqa: E402
import thinclient as tc  # noqa: E402

CFG = tcsettings.DEFAULTS['usb']


def iface(klass, sub='00', proto='00', usb_id='1234:5678'):
    return {'class': klass, 'subclass': sub, 'protocol': proto, 'id': usb_id}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)


class TheRule(unittest.TestCase):
    def test_allowed_classes(self):
        for klass, what in (('03', 'keyboard, mouse, FIDO key'), ('07', 'printer'), ('01', 'headset'),
                            ('e0', 'Bluetooth'), ('02', 'network (CDC)'), ('0a', 'CDC data'), ('09', 'hub'),
                            ('0b', 'signature token (smart card)'), ('0e', 'USB camera, on the PC itself')):
            with self.subTest(what=what):
                self.assertEqual(tcusb.decide(iface(klass), CFG)[0], tcusb.ALLOW)

    def test_blocked_classes(self):
        for klass, what in (('08', 'USB stick or disk'), ('06', 'camera, phone PTP/MTP'),
                            ('ff', 'vendor-specific without a network driver (MTP, ADB, card reader)'),
                            ('0d', 'anything else'), ('', 'no class')):
            with self.subTest(what=what):
                verdict, why = tcusb.decide(iface(klass), CFG)
                self.assertEqual(verdict, tcusb.BLOCK)
                self.assertTrue(why)

    def test_vendor_specific_with_a_network_or_bluetooth_driver(self):
        # the owner's TP-Link dongle (0bda:c820): Wi-Fi is vendor-specific (rtw88), Bluetooth is e0
        self.assertEqual(tcusb.decide(iface('ff', 'ff', 'ff', '0bda:c820'), CFG, net_module='rtw88_8821cu')[0],
                         tcusb.ALLOW)
        self.assertEqual(tcusb.decide(iface('ff', 'ff', 'ff', '0bda:c820'), CFG)[0], tcusb.BLOCK)

    def test_a_signature_token_listed_by_id(self):
        cfg = dict(CFG, allow_ids=['abcd:0001'])
        self.assertEqual(tcusb.decide(iface('ff', usb_id='abcd:0001'), cfg)[0], tcusb.ALLOW)
        self.assertEqual(tcusb.decide(iface('08', '06', '50', 'abcd:0001'), cfg)[0], tcusb.BLOCK,
                         "the token's storage part (driver CD) stays blocked")
        self.assertEqual(tcusb.decide(iface('ff', usb_id='abcd:0002'), cfg)[0], tcusb.BLOCK)

    def test_switch_mode_wifi_is_authorized_without_a_driver(self):
        ids = frozenset({'0bda:1a2b'})
        self.assertEqual(tcusb.decide(iface('08', '06', '50', '0bda:1a2b'), CFG, switch_ids=ids)[0],
                         tcusb.ALLOW_NO_DRIVER)
        self.assertEqual(tcusb.decide(iface('08', '06', '50', '0781:5567'), CFG, switch_ids=ids)[0], tcusb.BLOCK)

    def test_the_system_stick_and_the_new_stick_window(self):
        self.assertEqual(tcusb.decide(iface('08', '06', '50'), CFG, system=True)[0], tcusb.ALLOW)
        self.assertEqual(tcusb.decide(iface('08', '06', '50'), CFG, window=True)[0], tcusb.ALLOW)
        self.assertEqual(tcusb.decide(iface('06'), CFG, window=True)[0], tcusb.BLOCK, 'the window is for sticks only')
        self.assertEqual(tcusb.decide(iface('0d'), CFG, window=True)[0], tcusb.BLOCK)
        no_cameras = dict(CFG, allow_classes=[k for k in CFG['allow_classes'] if k != '0e'])
        self.assertEqual(tcusb.decide(iface('0e'), no_cameras, window=True)[0], tcusb.BLOCK)

    def test_usb_cameras_on_the_pc_and_on_their_desk(self):
        # owner, 22 December 2026: USB cameras (video 0e) work on the PC itself ("make sure cam, mic, speaker work");
        # 27 December 2026: the camera inside a second desk, so a desk may now be given one whole, like a headset
        self.assertIn('0e', CFG['allow_classes'])
        self.assertEqual(tcusb.decide(iface('0e'), CFG)[0], tcusb.ALLOW)
        self.assertIn('0e', tcusb.DESK_CLASSES)
        self.assertTrue(tcusb.desk_may_take(['0e', '0e', '01', '01']), 'a webcam with its microphone goes to a desk')
        self.assertTrue(tcusb.desk_may_take(['0e']))
        self.assertTrue(tcusb.desk_may_take(['0e', '0e', '03']), 'a webcam with buttons (HID)')
        self.assertFalse(tcusb.desk_may_take(['0e', '0e', '01', '01'], ['1', '1', '0', '0']),
                         'a camera whose class was blocked here (0e or 01 taken out of usb.allow_classes) stays')
        self.assertFalse(tcusb.desk_may_take(['0e', 'ff'], ['1', '0']), 'a blocked vendor part keeps it on the PC')
        self.assertFalse(tcusb.desk_may_take(['0e', '08']), 'a storage part keeps it on the PC')
        self.assertFalse(tcusb.desk_may_take(['06']), 'a still camera (PTP) never reaches a desk')

    def test_the_switch_off(self):
        off = dict(CFG, block_storage=False)
        for klass in ('08', '06', 'ff', '0e'):
            self.assertEqual(tcusb.decide(iface(klass), off)[0], tcusb.ALLOW)

    def test_hubs_are_always_allowed(self):
        self.assertEqual(tcusb.decide(iface('09'), dict(CFG, allow_classes=['03']))[0], tcusb.ALLOW)


class KernelLists(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_network_driver_found_by_modalias(self):
        write(os.path.join(self.dir, 'modules.dep'),
              'kernel/drivers/net/wireless/realtek/rtw88/rtw88_8821cu.ko.xz: kernel/drivers/net/wireless/realtek/rtw88/'
              'rtw88_usb.ko.xz\nkernel/drivers/misc/cardreader/rtsx_usb.ko.xz:\nkernel/drivers/net/usb/r8152.ko.xz:\n')
        write(os.path.join(self.dir, 'modules.alias'),
              'alias usb:v0BDApC820d*dc*dsc*dp*icFFiscFFipFFin* rtw88_8821cu\n'
              'alias usb:v0BDAp0129d*dc*dsc*dp*icFFiscFFipFFin* rtsx_usb\n'
              'alias usb:v0BDAp8153d*dc*dsc*dp*icFFiscFFip00in* r8152\nalias pci:v00008086d* e1000e\n')
        alias = 'usb:v0BDApC820d0200dcEFdsc02dp01icFFiscFFipFFin02'
        self.assertEqual(tcusb.net_driver(alias, self.dir), 'rtw88_8821cu')
        self.assertEqual(tcusb.net_driver('usb:v0BDAp8153d3000dc00dsc00dp00icFFiscFFip00in00', self.dir), 'r8152')
        self.assertEqual(tcusb.net_driver('usb:v0BDAp0129d3960dcFFdscFFdpFFicFFiscFFipFFin00', self.dir), '',
                         'a card reader is not a network driver')
        self.assertEqual(tcusb.net_driver('', self.dir), '')

    def test_usb_modeswitch_ids(self):
        rules = os.path.join(self.dir, '40-usb_modeswitch.rules')
        write(rules, '# Realtek RTL8821CU\nATTR{idVendor}=="0bda", ATTR{idProduct}=="1a2b", RUN+="usb_modeswitch \'/%k\'"\n'
                     'ATTRS{idVendor}=="12D1", ATTRS{idProduct}=="1446", RUN+="x"\n')
        self.assertEqual(tcusb.switch_ids([rules, os.path.join(self.dir, 'missing')]),
                         frozenset({'0bda:1a2b', '12d1:1446'}))


class FakePc(unittest.TestCase):
    """A PC's sysfs as the kernel shows it: the devices' tree, /sys/bus/usb/devices and /sys/class/block as links."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        self.devices = os.path.join(self.root, 'devices', 'pci0000:00', '0000:00:14.0')
        self.bus = os.path.join(self.root, 'bus')
        self.block = os.path.join(self.root, 'block')
        self.run_dir = os.path.join(self.root, 'run')
        self.proc = os.path.join(self.root, 'proc')
        self.probe = os.path.join(self.root, 'drivers_probe')
        self.mountinfo = os.path.join(self.root, 'mountinfo')
        self.config = os.path.join(self.root, 'usb.json')
        for folder in (self.bus, self.block, self.run_dir):
            os.makedirs(folder)
        write(self.mountinfo, '')
        write(self.probe, '')
        self.hub('usb2', bus=2)
        self.logged = []
        patches = mock.patch.multiple(
            tcusb, SYS_USB=self.bus, SYS_BLOCK=self.block, RUN=self.run_dir, PROC=self.proc, DRIVERS_PROBE=self.probe,
            MOUNTINFO=self.mountinfo, CONFIG=self.config, OWN_DEVICE=os.path.join(self.root, 'own'),
            MENU=os.path.join(self.root, 'menu'), CMDLINE=os.path.join(self.root, 'cmdline'),
            MODESWITCH_RULES=(os.path.join(self.root, 'rules'),), _ALIASES=[])
        patches.start()
        self.addCleanup(patches.stop)
        log = mock.patch.object(tcusb, 'log', self.logged.append)
        log.start()
        self.addCleanup(log.stop)
        write(os.path.join(self.root, 'cmdline'), 'boot=live tc_slot=a')

    def hub(self, name, bus):
        path = os.path.join(self.devices, name)
        write(os.path.join(path, 'interface_authorized_default'), '1')
        os.symlink(path, os.path.join(self.bus, name))
        iface_path = os.path.join(path, f'{bus}-0:1.0')
        write(os.path.join(iface_path, 'bInterfaceClass'), '09')
        write(os.path.join(iface_path, 'authorized'), '1')
        os.symlink(iface_path, os.path.join(self.bus, f'{bus}-0:1.0'))

    def device(self, port, usb_id, classes, authorized='1', devnum='3', name='Maker Thing', disk=''):
        path = os.path.join(self.devices, 'usb2', port)
        write(os.path.join(path, 'idVendor'), usb_id[:4])
        write(os.path.join(path, 'idProduct'), usb_id[5:])
        write(os.path.join(path, 'product'), name)
        write(os.path.join(path, 'devnum'), devnum)
        os.symlink(path, os.path.join(self.bus, port))
        for number, klass in enumerate(classes):
            iname = f'{port}:1.{number}'
            here = os.path.join(path, iname)
            write(os.path.join(here, 'bInterfaceClass'), klass)
            write(os.path.join(here, 'bInterfaceSubClass'), '06' if klass == '08' else '00')
            write(os.path.join(here, 'bInterfaceProtocol'), '50' if klass == '08' else '00')
            write(os.path.join(here, 'authorized'), authorized)
            write(os.path.join(here, 'modalias'), f'usb:v{usb_id[:4].upper()}p{usb_id[5:].upper()}d0100dc00dsc00dp00'
                                                  f'ic{klass.upper()}isc00ip00in0{number}')
            os.symlink(here, os.path.join(self.bus, iname))
            if disk and klass == '08':
                blk = os.path.join(here, 'host0', 'target0:0:0', '0:0:0:0', 'block', disk)
                write(os.path.join(blk, 'dev'), '8:16')
                write(os.path.join(blk, disk + '1', 'dev'), '8:17')
                os.makedirs(os.path.join(blk, 'holders'))
                os.makedirs(os.path.join(blk, disk + '1', 'holders'))
                os.symlink(blk, os.path.join(self.block, disk))
                os.symlink(os.path.join(blk, disk + '1'), os.path.join(self.block, disk + '1'))
        return path

    def authorized(self, port, number=0):
        return Path(self.bus, f'{port}:1.{number}', 'authorized').read_text(encoding='utf-8')

    def system_stick(self):
        self.device('2-1', '0781:5567', ['08'], devnum='2', name='System stick', disk='sdb')
        write(self.mountinfo, '25 1 8:17 / /run/live/medium ro,relatime - vfat /dev/sdb1 ro\n')


class Applying(FakePc):
    def test_the_start_blocks_every_stick_but_the_system(self):
        self.system_stick()
        self.device('2-2', '090c:1000', ['08'], name='Other stick')
        self.device('2-3', '046d:c31c', ['03', '03'], name='Keyboard')
        self.device('2-4', '04b8:0005', ['07'], authorized='0', name='Printer')
        self.device('2-5', '04f2:b6dd', ['0d', '0d'], name='Other device')
        self.device('2-6', '046d:0825', ['0e', '0e', '01', '01'], name='Webcam')   # allowed on the PC (22 Dec 2026)
        out = tcusb.apply()
        self.assertEqual(self.authorized('2-1'), '1', 'the system stick is never touched')
        self.assertEqual(self.authorized('2-2'), '0')
        self.assertEqual((self.authorized('2-3', 0), self.authorized('2-3', 1)), ('1', '1'))
        self.assertEqual(self.authorized('2-4'), '1')
        self.assertEqual(Path(self.probe).read_text(encoding='utf-8'), '2-4:1.0', 'the printer is given its driver')
        self.assertEqual(self.authorized('2-5'), '0')
        self.assertEqual([self.authorized('2-6', n) for n in range(4)], ['1', '1', '1', '1'], 'the webcam and its mic')
        self.assertEqual(Path(self.devices, 'usb2', 'interface_authorized_default').read_text(encoding='utf-8'), '0')
        self.assertEqual(out['allowed'], 1)
        self.assertEqual(out['blocked'], 3)
        blocked = json.loads(Path(self.run_dir, tcusb.BLOCKED_FILE).read_text(encoding='utf-8'))
        self.assertEqual([(b['usb'], b['id']) for b in blocked], [('2-2', '090c:1000'), ('2-5', '04f2:b6dd')])
        self.assertEqual(blocked[1]['interfaces'], ['0d/00/00'])
        self.assertTrue(any('blocked: USB device 090c:1000' in line and 'mass storage' in line for line in self.logged))
        system = json.loads(Path(self.run_dir, tcusb.SYSTEM_FILE).read_text(encoding='utf-8'))
        self.assertEqual(system, {'2-1': '2'})

    def test_a_mounted_usb_disk_is_kept_even_when_the_medium_is_not_found(self):
        self.device('2-1', '0781:5567', ['08'], devnum='2', disk='sdb')
        write(self.mountinfo, '25 1 8:17 / /run/thinclient-data rw - ext4 /dev/sdb1 rw\n')
        tcusb.apply()
        self.assertEqual(self.authorized('2-1'), '1')

    def test_another_stick_in_the_system_port_later_is_blocked(self):
        self.system_stick()
        tcusb.apply()
        shutil.rmtree(os.path.join(self.devices, 'usb2', '2-1'))
        os.unlink(os.path.join(self.bus, '2-1'))
        os.unlink(os.path.join(self.bus, '2-1:1.0'))
        write(self.mountinfo, '')
        self.device('2-1', '090c:1000', ['08'], authorized='0', devnum='9', name='Other stick')
        self.assertEqual(tcusb.udev('2-1:1.0', sys_root=self.bus), 'blocked',
                         'the port is the same, the device number is not')

    def test_the_switch_off_opens_everything_again(self):
        self.device('2-2', '090c:1000', ['08'], authorized='0')
        write(self.config, json.dumps({'block_storage': False, 'allow_classes': CFG['allow_classes']}))
        tcusb.apply()
        self.assertEqual(self.authorized('2-2'), '1')
        self.assertEqual(Path(self.devices, 'usb2', 'interface_authorized_default').read_text(encoding='utf-8'), '1')

    def test_a_broken_settings_file_keeps_the_block(self):
        write(self.config, json.dumps({'block_storage': 'no', 'allow_classes': ['08']}))
        self.assertTrue(tcusb.config()['block_storage'])
        self.assertNotIn('08', tcusb.config()['allow_classes'])

    def test_report(self):
        self.system_stick()
        self.device('2-2', '090c:1000', ['08'], name='Other stick')
        tcusb.apply()
        text = tcusb.report()
        self.assertIn('USB block: on', text)
        self.assertIn('port 2-1', text)
        self.assertIn('port 2-2 090c:1000 Other stick: interfaces 08/06/50: mass storage', text)
        self.assertIn('not authorized now: 1', text)


class NewDevices(FakePc):
    def test_udev_decides_each_new_interface(self):
        self.device('2-2', '090c:1000', ['08'], authorized='0', name='Stick')
        self.device('2-3', '046d:c31c', ['03'], authorized='0', name='Keyboard')
        self.device('2-6', '0b95:1790', ['ff'], authorized='0', name='USB Ethernet')
        self.assertEqual(tcusb.udev('2-2:1.0', sys_root=self.bus), 'blocked')
        self.assertEqual(self.authorized('2-2'), '0')
        self.assertEqual(tcusb.udev('2-3:1.0', sys_root=self.bus), tcusb.ALLOW)
        self.assertEqual(self.authorized('2-3'), '1')
        with mock.patch.object(tcusb, 'net_driver', return_value='ax88179_178a'):
            self.assertEqual(tcusb.udev('2-6:1.0', sys_root=self.bus), tcusb.ALLOW)
        self.assertEqual(tcusb.udev('usb2', sys_root=self.bus), 'bus')
        self.assertEqual(Path(self.devices, 'usb2', 'interface_authorized_default').read_text(encoding='utf-8'), '0')

    def test_a_device_on_a_new_bus_that_arrived_authorized_is_decided(self):
        # review, 20 December 2026: a dock's bus can show its devices before the bus is closed
        self.system_stick()
        self.device('2-2', '090c:1000', ['08'], name='Stick behind a dock')
        self.device('2-3', '046d:c31c', ['03'], name='Keyboard behind a dock')
        self.assertEqual(tcusb.udev('2-2:1.0', sys_root=self.bus), 'blocked')
        self.assertEqual(self.authorized('2-2'), '0')
        self.assertEqual(tcusb.udev('2-3:1.0', sys_root=self.bus), 'already')
        self.assertEqual(self.authorized('2-3'), '1')
        self.assertEqual(tcusb.udev('2-1:1.0', sys_root=self.bus), 'already', 'the system stick is kept')
        self.assertEqual(self.authorized('2-1'), '1')

    def test_a_storage_driver_bound_by_id_is_taken_off(self):
        # review, 20 December 2026: usb-storage and uas bind by vendor and product ID too, whatever the class says
        self.system_stick()
        self.device('2-2', '0781:5567', ['0b'], name='Says smart card')
        self.assertEqual(tcusb.bound('2-2:1.0', 'usb-storage', sys_root=self.bus), 'blocked')
        self.assertEqual(self.authorized('2-2'), '0')
        blocked = json.loads(Path(self.run_dir, tcusb.BLOCKED_FILE).read_text(encoding='utf-8'))
        self.assertIn('storage driver usb-storage bound', blocked[-1]['why'])
        self.device('2-4', '0bda:1a2b', ['08'], name='Driver CD')    # authorized for usb_modeswitch, no driver
        self.assertEqual(tcusb.bound('2-4:1.0', 'ums-realtek', sys_root=self.bus), 'blocked')
        self.assertEqual(tcusb.bound('2-1:1.0', 'uas', sys_root=self.bus), 'system', 'the system stick keeps its driver')
        self.assertEqual(self.authorized('2-1'), '1')
        self.device('2-5', '046d:c31c', ['03'])
        self.assertEqual(tcusb.bound('2-5:1.0', 'usbhid', sys_root=self.bus), 'other')
        self.assertEqual(self.authorized('2-5'), '1')

    def test_a_storage_driver_may_bind_while_a_new_stick_is_made_or_with_the_block_off(self):
        self.device('2-2', '090c:1000', ['08'], name='New stick')
        write(os.path.join(self.root, 'menu'), 'how=sdboot\n')
        write(os.path.join(self.proc, '4242', 'cmdline'), 'thinclient-make-stick')
        self.assertTrue(tcusb.open_window(4242))
        self.assertEqual(tcusb.bound('2-2:1.0', 'usb-storage', sys_root=self.bus), 'allowed')
        tcusb.apply(close=True)
        write(self.config, json.dumps({'block_storage': False}))
        Path(self.bus, '2-2:1.0', 'authorized').write_text('1', encoding='utf-8')
        self.assertEqual(tcusb.bound('2-2:1.0', 'usb-storage', sys_root=self.bus), 'allowed')
        self.assertEqual(self.authorized('2-2'), '1')

    def test_switch_mode_wifi_gets_no_driver(self):
        write(os.path.join(self.root, 'rules'), 'ATTR{idVendor}=="0bda", ATTR{idProduct}=="1a2b", RUN+="x"\n')
        self.device('2-2', '0bda:1a2b', ['08'], authorized='0', name='Driver CD')
        self.assertEqual(tcusb.udev('2-2:1.0', sys_root=self.bus), tcusb.ALLOW_NO_DRIVER)
        self.assertEqual(self.authorized('2-2'), '1')
        self.assertEqual(Path(self.probe).read_text(encoding='utf-8'), '', 'usb-storage is never bound by us')

    def test_make_a_new_stick_only_before_sign_in_and_only_while_it_runs(self):
        self.device('2-2', '090c:1000', ['08'], authorized='0', name='New stick')
        write(os.path.join(self.proc, '4242', 'cmdline'), '/usr/bin/python3\0/usr/local/sbin/thinclient-make-stick\0')
        write(os.path.join(self.proc, '4343', 'cmdline'), '/usr/bin/python3\0/usr/local/sbin/thinclient-web-helper\0')
        self.assertFalse(tcusb.open_window(4242), 'no window during a session')
        self.assertEqual(self.authorized('2-2'), '0')
        write(os.path.join(self.root, 'menu'), 'how=sdboot\n')
        self.assertFalse(tcusb.open_window(4343), 'only for Make a new stick')
        self.assertTrue(tcusb.open_window(4242))
        self.assertEqual(self.authorized('2-2'), '1', 'a stick already in gets its driver')
        self.device('2-3', '0951:1666', ['08'], authorized='0', name='Plugged later')
        self.assertEqual(tcusb.udev('2-3:1.0', sys_root=self.bus), tcusb.ALLOW)
        self.device('2-4', '04a9:3218', ['06'], authorized='0', name='Camera')
        self.assertEqual(tcusb.udev('2-4:1.0', sys_root=self.bus), 'blocked')
        tcusb.apply(close=True)
        self.assertFalse(os.path.exists(os.path.join(self.run_dir, tcusb.WINDOW_FILE)))
        self.assertEqual((self.authorized('2-2'), self.authorized('2-3')), ('0', '0'), 'blocked again at its end')

    def test_a_window_whose_process_ended_is_closed(self):
        write(os.path.join(self.root, 'menu'), 'how=sdboot\n')
        write(os.path.join(self.proc, '4242', 'cmdline'), 'thinclient-make-stick')
        self.assertTrue(tcusb.open_window(4242))
        shutil.rmtree(os.path.join(self.proc, '4242'))
        self.device('2-3', '0951:1666', ['08'], authorized='0')
        self.assertEqual(tcusb.udev('2-3:1.0', sys_root=self.bus), 'blocked')

    def test_a_new_stick_start_counts_as_before_sign_in(self):
        write(os.path.join(self.root, 'cmdline'), 'boot=live tc_mode=makestick')
        self.assertTrue(tcusb.before_sign_in())


class Desks(unittest.TestCase):
    """tchost passes a USB device whole to a desk only when no class of it is blocked (P309)."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        cfg = mock.patch.object(tcusb, 'config', return_value=dict(CFG, allow_ids=['abcd:0001']))
        cfg.start()
        self.addCleanup(cfg.stop)

    def usb(self, name, interfaces, usb_id='1111:2222', extra=None):
        base = os.path.join(self.root, name)
        write(os.path.join(base, 'busnum'), '1')
        write(os.path.join(base, 'devnum'), '7')
        write(os.path.join(base, 'removable'), 'removable')
        write(os.path.join(base, 'idVendor'), usb_id[:4])
        write(os.path.join(base, 'idProduct'), usb_id[5:])
        for number, (klass, authorized) in enumerate(interfaces):
            here = os.path.join(base, f'{name}:1.{number}')
            write(os.path.join(here, 'bInterfaceClass'), klass)
            write(os.path.join(here, 'bInterfaceSubClass'), '01' if klass == 'e0' else '00')
            write(os.path.join(here, 'bInterfaceProtocol'), '01' if klass == 'e0' else '00')
            write(os.path.join(here, 'authorized'), authorized)
            for sub in (extra or {}).get(number, ()):
                os.makedirs(os.path.join(here, '0003:1111:2222.0001', sub))

    def test_no_blocked_class_reaches_a_desk(self):
        self.usb('1-3', [('01', '1'), ('03', '1')])                     # headset with buttons
        self.usb('1-4', [('01', '1'), ('08', '0')])                     # headset with a driver CD
        self.usb('1-5', [('01', '1'), ('ff', '0')])                     # headset with a vendor part blocked here
        self.usb('1-6', [('08', '1')])                                   # a stick (even if authorized)
        self.usb('1-7', [('0b', '1')])                                   # a signature token (CCID)
        self.usb('1-8', [('ff', '1')], usb_id='abcd:0001')               # a vendor token in usb.allow_ids
        self.usb('1-9', [('ff', '1'), ('08', '0')], usb_id='abcd:0001')  # the same with its driver CD
        self.usb('1-10', [('03', '1')], extra={0: ['hidraw']})           # FIDO key: HID, no keyboard
        self.usb('1-11', [('03', '1'), ('03', '1')], extra={0: ['input'], 1: ['hidraw']})   # YubiKey: typing part
        self.usb('1-12', [('06', '1')])                                  # a still camera (PTP)
        found = [(d['usb'], d['kind']) for d in tchost.usb_devices(self.root)]
        self.assertEqual(found, [('1-3', 'sound'), ('1-7', 'token'), ('1-8', 'token'), ('1-10', 'token')])

    def test_a_usb_camera_is_one_device_for_one_desk(self):
        # 27 December 2026: a webcam (video 0e) goes to a desk whole, with its microphone, as one entry 'camera'
        self.usb('1-3', [('0e', '1'), ('0e', '1'), ('01', '1'), ('01', '1')])   # webcam with a microphone
        self.usb('1-4', [('0e', '1'), ('0e', '1')])                              # webcam without one
        self.usb('1-5', [('0e', '1'), ('0e', '1'), ('ff', '0')])                 # a vendor part blocked here
        self.usb('1-6', [('0e', '0'), ('0e', '0'), ('01', '1')])                 # 0e taken out of allow_classes
        found = [(d['usb'], d['kind']) for d in tchost.usb_devices(self.root)]
        self.assertEqual(found, [('1-3', 'camera'), ('1-4', 'camera')],
                         'a webcam with its microphone is listed once, so it is never passed twice or split')

    def test_desk_may_take(self):
        self.assertTrue(tcusb.desk_may_take(['01', '03']))
        self.assertFalse(tcusb.desk_may_take(['01', '08']))
        self.assertFalse(tcusb.desk_may_take(['01', '03'], ['1', '0']))
        self.assertFalse(tcusb.desk_may_take(['ff']))
        self.assertTrue(tcusb.desk_may_take(['ff'], vendor_ok=True))
        self.assertFalse(tcusb.desk_may_take([]))


class Settings(unittest.TestCase):
    def test_defaults(self):
        s = tcsettings.check({})
        self.assertTrue(s['usb']['block_storage'])
        self.assertEqual(s['usb']['allow_classes'], ['01', '02', '03', '07', '09', '0a', '0b', '0e', 'e0'])
        self.assertEqual(s['usb']['allow_ids'], [])
        files = tcsettings.files(s)
        self.assertEqual(json.loads(files['etc/thinclient/usb.json'][0]), s['usb'])
        self.assertEqual(files['etc/thinclient/usb.json'][1], 'usb')

    def test_limits(self):
        for bad, words in (({'block_storage': 'yes'}, 'true or false'),
                           ({'allow_classes': ['03', '09', '08']}, 'never 08'),
                           ({'allow_classes': ['03', '09', 'ff']}, 'never ff'),
                           ({'allow_classes': ['03', '09', '06']}, 'never 06'),
                           ({'allow_classes': ['01', '09']}, 'must keep 03'),
                           ({'allow_classes': ['03', '07']}, 'must keep 09'),
                           ({'allow_classes': ['03', '09', '7']}, 'two lower-case hex'),
                           ({'allow_classes': ['03', '09', '0E']}, 'two lower-case hex'),
                           ({'allow_classes': ['03', '09', '09']}, 'twice'),
                           ({'allow_classes': '03'}, 'must be a list'),
                           ({'allow_ids': ['abcd-0001']}, 'vvvv:pppp'),
                           ({'allow_ids': ['abcd:0001', 'abcd:0001']}, 'twice'),
                           ({'allow_ids': ['abcd:%04x' % n for n in range(33)]}, '0 to 32')):
            with self.subTest(bad=bad):
                with self.assertRaises(tcsettings.SettingsError) as caught:
                    tcsettings.check({'usb': bad})
                self.assertIn(words, str(caught.exception))
        s = tcsettings.check({'usb': {'allow_classes': ['03', '09', '0e'], 'allow_ids': ['096e:0807']}})
        self.assertEqual(s['usb']['allow_classes'], ['03', '09', '0e'])

    def test_left_out_of_the_signed_file_at_its_defaults(self):
        profile = tc.merged({})
        out = tc.leave_out_defaults(tcsettings.check(tc.operational(profile)))
        self.assertNotIn('usb', out, 'images built before P309 still take the file')
        profile = tc.merged({'usb': {'block_storage': False}})
        out = tc.leave_out_defaults(tcsettings.check(tc.operational(profile)))
        self.assertEqual(out['usb'], {'block_storage': False})

    def test_a_change_applies_at_once(self):
        text = (SBIN / 'thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'usb': [['/usr/local/sbin/thinclient-usb', 'apply']]", text)


class Wiring(unittest.TestCase):
    def test_units_rule_and_enabling(self):
        early = (UNITS / 'thinclient-usb.service').read_text(encoding='utf-8')
        self.assertIn('WantedBy=sysinit.target', early)
        self.assertIn('DefaultDependencies=no', early)
        for unit in ('thinclient-install.service', 'thinclient-kiosk.service', 'thinclient-host-mode.service'):
            self.assertIn(unit, early.split('Before=')[1].splitlines()[0])
        self.assertNotIn('thinclient-menu', early, 'it runs in the menu and the tool modes too')
        session = (UNITS / 'thinclient-usb-session.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-usb apply --close', session)
        self.assertIn('thinclient-kiosk.service', session)
        self.assertIn('WantedBy=multi-user.target', session)
        rule = (RFS / 'etc/udev/rules.d/70-thinclient-usb.rules').read_text(encoding='utf-8')
        self.assertIn('ENV{DEVTYPE}=="usb_interface", RUN+="/usr/local/sbin/thinclient-usb udev %p"', rule)
        self.assertNotIn('ATTR{authorized}', rule, 'interfaces already authorized are decided too (a dock)')
        self.assertIn('ACTION=="bind", SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_interface", DRIVER=="usb-storage|uas|ums-*", '
                      'RUN+="/usr/local/sbin/thinclient-usb bound %p $driver"', rule)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-usb.service thinclient-usb-session.service', customize)

    def test_every_program_is_made_executable(self):
        """customize.sh copies the rendered files as they are (cp -a) and makes each program executable by name: a
        program left out comes out 0644 (thinclient-usb did, virtual-PC round of 20 December 2026: its service, the
        udev rule and "Make a new stick" failed with "Permission denied")."""
        import re
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8').replace('\\\n', ' ')
        named = set()
        for line in customize.splitlines():
            found = re.search(r'\bchmod 755 (.*)', line)
            if found:
                named |= set(re.findall(r'"\$root(/[^"]+)"', found.group(1)))
        for folder in ('usr/local/sbin', 'usr/local/bin', 'usr/lib/systemd/system-generators'):
            for program in sorted((RFS / folder).iterdir()):
                if program.is_file():
                    self.assertIn(f'/{folder}/{program.name}', named, f'{folder}/{program.name}: no chmod 755')

    def test_the_report_carries_it(self):
        report = (SBIN / 'thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("['/usr/local/sbin/thinclient-usb', 'report']", report)
        self.assertIn("'-t', 'thinclient-usb'", report)
        self.assertIn("'usb'", (SBIN / 'tc-diag').read_text(encoding='utf-8').split('SECTIONS = ')[1].splitlines()[0])

    def test_make_a_new_stick_opens_and_closes_the_window(self):
        os.environ['THINCLIENT_SBIN'] = str(SBIN)
        loader = importlib.machinery.SourceFileLoader('tc_make_stick_usb', str(SBIN / 'thinclient-make-stick'))
        spec = importlib.util.spec_from_loader('tc_make_stick_usb', loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        calls = []
        with mock.patch.object(mod, 'run', lambda c, check=True: calls.append(c) or mock.Mock(returncode=0)), \
                mock.patch.object(mod, '_main', side_effect=RuntimeError('broken')), \
                mock.patch.object(mod.os.path, 'exists', return_value=True):
            with self.assertRaises(RuntimeError):
                mod.main()
        self.assertEqual(calls[0], [mod.USB_TOOL, 'open', str(os.getpid())])
        self.assertEqual(calls[-1], [mod.USB_TOOL, 'close'], 'closed however it ends')
        text = (SBIN / 'thinclient-make-stick').read_text(encoding='utf-8')
        self.assertLess(text.index('with usb_window():'), text.index('at_start = '),
                        'sticks already in count as there at the start')

    def test_the_tool_never_stops_a_start(self):
        loader = importlib.machinery.SourceFileLoader('tc_usb_tool', str(SBIN / 'thinclient-usb'))
        spec = importlib.util.spec_from_loader('tc_usb_tool', loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        with mock.patch.object(mod.tcusb, 'apply', side_effect=OSError('read-only')), \
                mock.patch.object(mod.tcusb, 'log'):
            self.assertEqual(mod.main(['thinclient-usb', 'apply']), 0)
        with mock.patch.object(mod.tcusb, 'open_window', return_value=False):
            self.assertEqual(mod.main(['thinclient-usb', 'open', '12']), 1)



class SmartCards(unittest.TestCase):
    """The smart-card software for signature tokens (owner, 20 December 2026: "all go"): the packages, pcscd's socket,
    and OpenSC's PKCS#11 module listed in the kiosk's NSS store at every start."""

    def test_packages_and_service(self):
        for package in ('pcscd', 'libccid', 'opensc-pkcs11'):
            self.assertIn(package, tc.CORE_PACKAGES)
        for package in ('opensc', 'libnss3-tools'):
            self.assertNotIn(package, tc.CORE_PACKAGES, 'the module only, no tools')
        self.assertIn('in_root systemctl enable pcscd.socket', (MODULE / 'customize.sh').read_text(encoding='utf-8'))

    def test_the_module_list(self):
        text = (RFS / 'usr/share/thinclient/nssdb/pkcs11.txt').read_text(encoding='utf-8')
        blocks = [b.splitlines() for b in text.strip().split('\n\n')]
        self.assertEqual(blocks[0][:2], ['library=', 'name=NSS Internal PKCS #11 Module'])
        self.assertIn("configdir='sql:@NSSDB@'", blocks[0][2])
        self.assertTrue(blocks[0][3].startswith('NSS=Flags=internal,critical'))
        self.assertEqual(blocks[1], ['library=/usr/lib/x86_64-linux-gnu/opensc-pkcs11.so', 'name=OpenSC'])

    def test_the_launcher_makes_it_fresh_at_every_start(self):
        launcher = tc.kiosk_launcher(tc.check_profile({}))
        steps = launcher[launcher.index('nssdb="$HOME/.pki/nssdb"'):launcher.index('pkcs11.txt"\n') + len('pkcs11.txt"')]
        self.assertLess(launcher.index('nssdb='), launcher.index('exec /usr/bin/chromium'))
        if os.name != 'posix' or not shutil.which('sh') or not shutil.which('sed'):
            self.skipTest('needs a POSIX shell')
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        write(os.path.join(home, '.pki', 'nssdb', 'cert9.db'), 'left from before')
        script = steps.replace('/usr/share/thinclient/nssdb/pkcs11.txt',
                               str(RFS / 'usr/share/thinclient/nssdb/pkcs11.txt'))
        import subprocess
        subprocess.run(['sh', '-eu', '-c', script], check=True, env={'HOME': home, 'PATH': os.environ['PATH']})
        made = Path(home, '.pki', 'nssdb')
        self.assertEqual(sorted(os.listdir(made)), ['pkcs11.txt'], 'nothing is kept from an earlier start')
        self.assertIn(f"configdir='sql:{made}'", (made / 'pkcs11.txt').read_text(encoding='utf-8'))
        self.assertEqual(oct(made.stat().st_mode & 0o777), '0o700')


if __name__ == '__main__':
    unittest.main()
