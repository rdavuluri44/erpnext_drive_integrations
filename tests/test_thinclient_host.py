"""One image that adapts to the PC (P281; owner, 16-17 December 2026): the host settings (defaults, ranges, pinned seats,
left out of the signed file at their defaults), the mode decision (a desk VM, install starts, a stick with the agreed
install suggestion, the office desktop, no virtualization, too little memory, one monitor, no room for the desks'
disks), the desks' count, memory and processors, the monitors in port order and their capacity, the seats (hubs,
receivers, loose devices first come, pins, devices keeping their desk, the PC's own Bluetooth on desk 1), QEMU's line
for a desk (its system read-only, its own disk, virtio devices, its own user, no sound without sound drivers), the
desks' identities, the PC's own enrolment and approval first ("The PC joins too": the kiosk with "This PC" until the
PC has joined, then the host screen), the host screen (no input, each desk on its monitor, the agreed texts only), the
channel between a desk and the host (its version and "ready" only), the firewall, the priorities in the slices, the
units' conditions, the first-start page's agreed line and the labels. The image's own files are imported for real; the PC's sysfs,
systemctl and QEMU are faked. The virtual PC check is in docs/guides/thin-clients.md (P281). Written with AI assistance
(Claude Code)."""
import configparser
import copy
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
UNITS = RFS / 'etc/systemd/system'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import thinclient as tc  # noqa: E402
import tchost  # noqa: E402
import tcsettings  # noqa: E402


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


own_device = load('test_thinclient_own_device_for_host', ROOT / 'tests' / 'test_thinclient_own_device.py')
host_cli = load('thinclient_host_cli', RFS / 'usr/local/sbin/thinclient-host')
desk_cli = load('thinclient_desk_cli', RFS / 'usr/local/sbin/thinclient-desk')

GOOD = dict(line='boot=live quiet tc_slot=A tc_esp=abc', own_disk='/dev/sda', internal=True, desktop=False, kvm=True,
            qemu=True, mem_mb=7800, floor_mb=8 * 1024 * 90 // 100, monitors=3, desks_part='/dev/sda7',
            free_bytes=None, cores=4, connected=2)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)


def unit(name):
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    parser.read(UNITS / name, encoding='utf-8')
    return parser


class Settings(unittest.TestCase):
    def test_defaults_are_the_owners(self):
        h = tcsettings.DEFAULTS['host']
        self.assertEqual(h, {'enabled': True, 'min_memory_gb': 8, 'second_desk_memory_gb': 16, 'desks_max': 2,
                             'min_cpu_cores': 4, 'min_monitors': 1, 'zram_percent': 50, 'swap_gb': 32,
                             'desk_memory_mb': 0, 'seats': [], 'bluetooth_hold_seconds': 120,
                             'localsend_port': 53318, 'desk_room_margin_mb': 512})
        self.assertEqual(tcsettings.LIMITS['host.localsend_port'], (1025, 65532))
        self.assertEqual(tcsettings.LIMITS['host.desks_max'], (1, 4))
        self.assertEqual(tcsettings.LIMITS['host.min_memory_gb'], (8, 64))
        self.assertIn('host', tcsettings.GROUPS)

    def test_ranges_and_pins_are_checked(self):
        def errors(**kw):
            return tcsettings.host_errors(dict(copy.deepcopy(tcsettings.DEFAULTS['host']), **kw))
        self.assertEqual(errors(), [])
        self.assertTrue(errors(enabled='yes'))
        self.assertTrue(errors(min_memory_gb=4))
        self.assertTrue(errors(desks_max=5))
        self.assertTrue(errors(desks_max=0))
        self.assertEqual(errors(desk_memory_mb=0), [])
        self.assertTrue(errors(desk_memory_mb=512))
        self.assertEqual(errors(desk_memory_mb=3072), [])
        self.assertEqual(errors(seats=[{'desk': 2, 'usb': '1-2.3'}, {'desk': 2, 'output': 'HDMI-A-2'}]), [])
        self.assertTrue(errors(seats=[{'desk': 5, 'usb': '1-2'}]))
        self.assertTrue(errors(seats=[{'desk': 2, 'usb': '/dev/input/event3'}]))
        self.assertTrue(errors(seats=[{'desk': 2, 'usb': '1-2', 'output': 'DP-1'}]))
        self.assertTrue(errors(seats=[{'desk': 1, 'usb': '1-2'}, {'desk': 2, 'usb': '1-2'}]), 'pinned twice')
        self.assertTrue(errors(seats=[{'usb': '1-2'}]))
        # LocalSend for desks (P326 with P281): desk 1's port; the four ports leave LocalSend's own, the build VM's SSH
        # forward and the local APIs free
        self.assertEqual(errors(localsend_port=40000), [])
        self.assertEqual(errors(localsend_port=65532), [])
        for bad in (1024, 65533, '53318', True, 53314, 53317, 22218, 8770, 8762):
            self.assertTrue(errors(localsend_port=bad), bad)
        self.assertEqual(errors(localsend_port=53313), [])

    def test_signed_file_takes_the_group_and_writes_host_json(self):
        s = tcsettings.check({'host': {'desks_max': 3}})
        self.assertEqual(s['host']['desks_max'], 3)
        text, group = tcsettings.files(s)[tcsettings.HOST_FILE.lstrip('/')]
        self.assertEqual(json.loads(text)['desks_max'], 3)
        self.assertEqual(group, 'host')
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'host': {'desks_max': 9}})

    def test_left_out_of_the_signed_file_at_its_defaults(self):
        profile = tc.merged({})
        self.assertNotIn('host', tc.leave_out_defaults(tc.operational(profile)))
        profile = tc.merged({'host': {'desks_max': 4}})
        self.assertEqual(tc.leave_out_defaults(tc.operational(profile))['host'], {'desks_max': 4})

    def test_settings_service_restarts_nothing_for_the_group_and_keeps_the_copy(self):
        # P295: nothing restarts; the PC keeps the applied host settings on TC_DESKS at once, also on one desk
        source = (RFS / 'usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'host': [['/usr/local/sbin/thinclient-host', 'keep-settings']],", source)
        unit = (UNITS / 'thinclient-settings.service').read_text(encoding='utf-8')
        self.assertIn('ExecStartPost=-/usr/local/sbin/thinclient-host keep-settings', unit)

    def test_kept_copy_checked_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'host.json')
            self.assertEqual(tchost.settings(path), tcsettings.DEFAULTS['host'])
            write(path, json.dumps({'desks_max': 9}))
            self.assertEqual(tchost.settings(path), tcsettings.DEFAULTS['host'], 'out of range: the defaults')
            write(path, json.dumps({'desks_max': 3, 'enabled': False}))
            self.assertEqual(tchost.settings(path)['desks_max'], 3)
            self.assertFalse(tchost.settings(path)['enabled'])


class Decide(unittest.TestCase):
    cfg = copy.deepcopy(tcsettings.DEFAULTS['host'])

    def decide(self, cfg=None, **kw):
        return tchost.decide(cfg or self.cfg, dict(GOOD, **kw))

    def test_host_when_every_condition_holds(self):
        mode, reason, suggest = self.decide(mem_mb=15800)
        self.assertEqual(mode, tchost.HOST)
        self.assertIn('2 desks', reason)
        self.assertFalse(suggest)
        # 21 December 2026: an 8 GB PC is a host too, with desk 1 alone (host.second_desk_memory_gb)
        mode, reason, _ = self.decide()
        self.assertEqual(mode, tchost.HOST)
        self.assertIn('host.second_desk_memory_gb', reason)

    def test_a_desk_vm_is_never_a_host(self):
        self.assertEqual(self.decide(line='boot=live tc_desk=2')[0], tchost.DESK)

    def test_install_and_other_modes_stay_native(self):
        for mode in ('install', 'erase', 'remove', 'reset', 'makestick'):
            self.assertEqual(self.decide(line=f'boot=live tc_mode={mode}')[0], tchost.NATIVE)

    def test_switched_off(self):
        cfg = dict(self.cfg, enabled=False)
        self.assertEqual(self.decide(cfg)[0], tchost.NATIVE)

    def test_a_stick_on_a_capable_pc_suggests_installing(self):
        mode, reason, suggest = self.decide(internal=False)
        self.assertEqual(mode, tchost.NATIVE)
        self.assertIn('stick', reason)
        self.assertTrue(suggest)
        self.assertFalse(self.decide(internal=False, kvm=False)[2], 'no virtualization: no suggestion')
        self.assertFalse(self.decide(internal=False, mem_mb=4000)[2], 'too little memory: no suggestion')
        self.assertFalse(self.decide(internal=False, monitors=1)[2], 'one monitor: no suggestion')

    def test_office_desktop_no_kvm_no_qemu_memory_monitors(self):
        # Owner, 23 December 2026: no desks next to Windows (they were allowed from 20 to 23 December 2026)
        self.assertEqual(self.decide(desktop=True)[0], tchost.NATIVE)
        self.assertIn('next to Windows: one desk', self.decide(desktop=True)[1])
        self.assertIn('virtualization', self.decide(kvm=False)[1])
        self.assertIn('QEMU', self.decide(qemu=False)[1])
        self.assertIn('8 GB', self.decide(mem_mb=4000)[1])
        self.assertEqual(self.decide(monitors=1)[0], tchost.NATIVE)
        self.assertEqual(self.decide(dict(self.cfg, desks_max=1))[0], tchost.NATIVE)
        self.assertEqual(self.decide(own_disk='')[0], tchost.NATIVE)

    def test_room_for_the_desks_disks(self):
        self.assertEqual(self.decide(desks_part='', free_bytes=None)[0], tchost.NATIVE)
        self.assertEqual(self.decide(desks_part='', free_bytes=100 * tchost.MIB)[0], tchost.NATIVE)
        self.assertEqual(self.decide(desks_part='', free_bytes=20 * tchost.GIB)[0], tchost.HOST)

    def test_memory_floor_as_sold_and_only_test_images_lower_it(self):
        self.assertEqual(tchost.memory_floor_mb(self.cfg), 8 * 1024 * 90 // 100)
        self.assertEqual(tchost.memory_floor_mb(self.cfg, 'tc_host_test_mb=3000', test=False), 8 * 1024 * 90 // 100)
        self.assertEqual(tchost.memory_floor_mb(self.cfg, 'tc_host_test_mb=3000', test=True), 3000)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'floor')
            write(path, '3500\n')
            self.assertEqual(tchost.memory_floor_mb(self.cfg, '', test=True, test_file=path), 3500)
            self.assertEqual(tchost.memory_floor_mb(self.cfg, '', test=False, test_file=path), 8 * 1024 * 90 // 100)

    def test_counts_memory_and_processors(self):
        self.assertEqual(tchost.desk_count(self.cfg, 3), 2)
        self.assertEqual(tchost.desk_count(dict(self.cfg, desks_max=4), 3), 3, 'capped by the monitors')
        self.assertEqual(tchost.desk_count(dict(self.cfg, desks_max=4), 8), 4)
        self.assertEqual(tchost.desk_memory(self.cfg, 7800, 2), 3388)
        self.assertEqual(tchost.desk_memory(self.cfg, 64000, 2), 4096)
        self.assertEqual(tchost.desk_memory(self.cfg, 3000, 2), 1536)
        self.assertEqual(tchost.desk_memory(dict(self.cfg, desk_memory_mb=2048), 7800, 2), 2048)
        self.assertEqual(tchost.desk_cpus(8, 1), 8)
        self.assertEqual(tchost.desk_cpus(8, 2), 4)
        self.assertEqual(tchost.desk_cpus(8, 3), 2)
        self.assertEqual(tchost.desk_cpus(2, 2), 2)


class Monitors(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.drm = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def port(self, name, status='disconnected', modes='', cid=None):
        write(os.path.join(self.drm, name, 'status'), status)
        write(os.path.join(self.drm, name, 'modes'), modes)
        if cid is not None:
            write(os.path.join(self.drm, name, 'connector_id'), str(cid))

    def test_ports_in_order_built_in_panel_first(self):
        self.port('card0-HDMI-A-1', 'connected', '1920x1080\n1280x720', cid=90)
        self.port('card0-DP-1', 'connected', '2560x1440', cid=80)
        self.port('card0-eDP-1', 'connected', '1366x768', cid=100)
        self.port('card0-Writeback-1')
        os.makedirs(os.path.join(self.drm, 'card0'))
        found = tchost.outputs(self.drm)
        self.assertEqual([o['name'] for o in found], ['eDP-1', 'DP-1', 'HDMI-A-1'])
        self.assertEqual(found[1]['mode'], (2560, 1440))
        self.assertTrue(found[0]['internal'])
        self.assertEqual(tchost.capacity(found, lambda card: 2), 2, 'capped by the CRTCs')
        self.assertEqual(tchost.capacity(found, lambda card: None), 3, 'the ports when the card cannot be asked')

    def test_desks_take_ports_in_order_unless_pinned(self):
        found = [{'name': n} for n in ('DP-1', 'HDMI-A-1', 'HDMI-A-2')]
        self.assertEqual(tchost.desk_outputs(found, 2), {1: 'DP-1', 2: 'HDMI-A-1'})
        pins = [{'desk': 1, 'output': 'HDMI-A-2'}, {'desk': 3, 'output': 'DP-1'}]
        self.assertEqual(tchost.desk_outputs(found, 2, pins), {1: 'HDMI-A-2', 2: 'DP-1'})


class Seats(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def evdev(self, n, usb, kind, name='dev'):
        real = os.path.join(self.root, 'devices', 'pci0000:00', 'usb1', *usb_chain(usb), f'{usb}:1.0', 'input',
                            f'input{n}') if usb else os.path.join(self.root, 'devices', 'platform', 'i8042',
                                                                  'serio0', 'input', f'input{n}')
        caps = {'keyboard': {'ev': '120013', 'key': hex((1 << 30) | (1 << 44) | (1 << 28))[2:], 'rel': '0'},
                'mouse': {'ev': '17', 'key': hex(1 << 0x110)[2:], 'rel': '3'},
                'touchpad': {'ev': 'b', 'key': hex(1 << 0x110)[2:], 'rel': '0', 'abs': hex(1 << 0x35)[2:]}}[kind]
        for k, v in caps.items():
            write(os.path.join(real, 'capabilities', k), v)
        write(os.path.join(real, 'name'), name)
        os.makedirs(os.path.join(self.root, 'class', f'event{n}'), exist_ok=True)
        os.symlink(real, os.path.join(self.root, 'class', f'event{n}', 'device'))

    def test_keyboards_and_mice_found_with_their_ports(self):
        self.evdev(3, '1-2.1', 'keyboard', 'kbd A')
        self.evdev(4, '1-2.2', 'mouse')
        self.evdev(5, '', 'keyboard', 'AT keyboard')
        self.evdev(6, '1-4', 'touchpad')
        found = tchost.input_devices(os.path.join(self.root, 'class'))
        self.assertEqual([(d['event'], d['kind'], d['usb']) for d in found],
                         [('event3', 'keyboard', '1-2.1'), ('event4', 'mouse', '1-2.2'), ('event5', 'keyboard', '')])

    def seat(self, seats, devs):
        return [seats.get(tchost.device_key(d)) for d in devs]

    def test_two_keyboards_wait_for_a_key_then_their_hub_follows(self):
        # Owner, 18 December 2026: keyboards are bound by a key press, not by the order they are plugged in.
        devs = [dev('keyboard', '1-2.1'), dev('mouse', '1-2.2'), dev('keyboard', '1-3.1'), dev('mouse', '1-3.4')]
        seats = tchost.assign_seats(devs, 2)
        self.assertEqual(self.seat(seats, devs), [None, None, None, None], 'two keyboards: every desk asks')
        self.assertEqual(tchost.asking_desk(seats, devs, [1, 2]), 1, 'one desk asks at a time, the lowest first')
        self.assertEqual(tchost.prompt_for(seats, devs), tchost.PRESS_KEY)
        seats = tchost.assign_seats(devs, 2, (), {tchost.device_key(devs[2]): 1})    # a key on the second keyboard
        self.assertEqual(self.seat(seats, devs), [None, None, 1, 1], 'its mouse on the same hub follows')
        self.assertEqual(tchost.asking_desk(seats, devs, [1, 2]), 2)
        seats = tchost.assign_seats(devs, 2, (), dict(seats, **{tchost.device_key(devs[0]): 2}))
        self.assertEqual(self.seat(seats, devs), [2, 2, 1, 1])
        self.assertIsNone(tchost.asking_desk(seats, devs, [1, 2]))
        self.assertEqual(tchost.free_keyboards(seats, devs), [])

    def test_desk_1_binds_by_itself_with_one_keyboard(self):
        devs = [dev('keyboard', '1-5', 'receiver'), dev('mouse', '1-5', 'receiver')]
        seats = tchost.assign_seats(devs, 2)
        self.assertEqual(self.seat(seats, devs), [1, 1], 'one keyboard group and desk 1 has none: no question')
        self.assertEqual(tchost.asking_desk(seats, devs, [1, 2]), 2)
        self.assertEqual(tchost.prompt_for(seats, devs), tchost.PLUG_KEYBOARD, 'no free keyboard: plug one in')
        loose = [dev('keyboard', '1-1'), dev('mouse', '1-2')]
        seats = tchost.assign_seats(loose, 2)
        self.assertEqual(self.seat(seats, loose), [1, 1], 'a loose mouse goes to the desk with a keyboard')
        more = devs + [dev('keyboard', '1-7')]
        seats = tchost.assign_seats(more, 2, (), seats)
        self.assertEqual(self.seat(seats, more), [None, None, None], 'two keyboards and none bound: both ask')
        seats = tchost.assign_seats(more, 2, (), {tchost.device_key(devs[0]): 1})
        self.assertEqual(self.seat(seats, more), [1, 1, None], 'a second keyboard plugged in later is free')
        self.assertEqual(tchost.asking_desk(seats, more, [1, 2]), 2)
        self.assertEqual(tchost.prompt_for(seats, more), tchost.PRESS_KEY)

    def test_unplugging_frees_a_keyboard(self):
        devs = [dev('keyboard', '1-2.1'), dev('mouse', '1-2.2'), dev('keyboard', '1-3.1')]
        previous = {tchost.device_key(devs[0]): 2, tchost.device_key(devs[1]): 2, tchost.device_key(devs[2]): 1}
        seats = tchost.assign_seats(devs, 2, (), previous)
        self.assertEqual(self.seat(seats, devs), [2, 2, 1])
        seats = tchost.assign_seats(devs[1:2] + devs[2:], 2, (), seats)    # desk 2's keyboard unplugged
        self.assertNotIn(tchost.device_key(devs[0]), seats)
        self.assertEqual(tchost.asking_desk(seats, devs[1:], [1, 2]), 2)
        self.assertEqual(seats[tchost.device_key(devs[1])], 2, 'its mouse stays bound while plugged in')
        seats = tchost.assign_seats(devs, 2, (), seats)     # plugged in again on the same hub: the hub's desk
        self.assertEqual(seats[tchost.device_key(devs[0])], 2)
        alone = [devs[0], dev('keyboard', '1-3.1')]
        seats = tchost.assign_seats(alone, 2, (), {tchost.device_key(alone[1]): 1})
        self.assertIsNone(seats.get(tchost.device_key(alone[0])), 'alone on its hub: free until a key binds it')

    def test_builtin_and_ps2_devices(self):
        devs = [dev('keyboard', ''), dev('mouse', '1-1'), dev('keyboard', '1-2'), dev('mouse', '1-4')]
        seats = tchost.assign_seats(devs, 2, builtin_seat=True)    # a laptop: its own keyboard is desk 1's
        self.assertEqual(self.seat(seats, devs), [1, 1, None, None])
        self.assertEqual(tchost.asking_desk(seats, devs, [1, 2], True), 2)
        seats = tchost.assign_seats(devs, 2)                        # a desktop: the PS/2 one does not count
        self.assertEqual(self.seat(seats, devs), [1, 1, 1, None], 'the PS/2 one does not count: the USB one is desk 1\'s')
        self.assertEqual(tchost.asking_desk(seats, devs, [1, 2]), 2)
        ps2 = [dev('keyboard', '', 'AT Translated Set 2 keyboard'), dev('mouse', '', 'PS/2 mouse'),
               dev('keyboard', '1-2.1'), dev('mouse', '1-2.2')]
        seats = tchost.assign_seats(ps2, 2)
        self.assertEqual(self.seat(seats, ps2), [1, 1, 1, 1], "a desktop's PS/2 pair does not stop desk 1 binding")

    def test_pins_win(self):
        devs = [dev('keyboard', '1-2.1'), dev('mouse', '1-2.2'), dev('keyboard', '1-3.1'), dev('mouse', '1-3.2')]
        seats = tchost.assign_seats(devs, 2, [{'desk': 2, 'usb': '1-2'}])
        self.assertEqual(self.seat(seats, devs), [2, 2, None, None])
        seats = tchost.assign_seats(devs, 2, [{'desk': 2, 'usb': '1-2'}], {tchost.device_key(devs[0]): 1})
        self.assertEqual(self.seat(seats, devs)[:2], [2, 2], 'a pin wins over a key press')
        self.assertEqual(tchost.assign_seats(devs[:1], 1, [{'desk': 3, 'usb': '1-2'}])[tchost.device_key(devs[0])], 1,
                         'a pin to a desk this PC does not have is ignored (one keyboard: desk 1 by itself)')

    def test_bluetooth_and_sound(self):
        own = dict(dev('bluetooth', '1-14'), fixed=True)
        dongle = dict(dev('bluetooth', '1-3.3'), fixed=False)
        headset = dict(dev('sound', '1-7'), fixed=False)
        devs = [own, dev('keyboard', '1-2.1'), dev('mouse', '1-2.2'), dev('keyboard', '1-3.1'), dev('mouse', '1-3.2'),
                dongle, headset]
        previous = {tchost.device_key(devs[1]): 1, tchost.device_key(devs[3]): 2}
        seats = tchost.assign_seats(devs, 2, (), previous)
        self.assertEqual(seats[tchost.device_key(own)], 1, "the PC's own Bluetooth: desk 1")
        self.assertEqual(seats[tchost.device_key(dongle)], 2, 'on desk 2\'s hub: desk 2')
        self.assertEqual(seats[tchost.device_key(headset)], 2, "desk 1 has the PC's own sound")

    def test_cameras_follow_the_seat_rule(self):
        # 27 December 2026: a USB camera goes to its desk by the rule of headsets; the PC's own (built-in, fixed
        # port) camera goes to desk 1 like the PC's own keyboard, touchpad and sound; a pin wins
        builtin = dict(dev('camera', '1-5'), fixed=True)
        on_hub2 = dict(dev('camera', '1-3.4'), fixed=False)
        loose = dict(dev('camera', '1-7'), fixed=False)
        kbds = [dev('keyboard', '1-2.1'), dev('mouse', '1-2.2'), dev('keyboard', '1-3.1'), dev('mouse', '1-3.2')]
        previous = {tchost.device_key(kbds[0]): 1, tchost.device_key(kbds[2]): 2}
        seats = tchost.assign_seats(kbds + [builtin, on_hub2], 2, (), previous)
        self.assertEqual(seats[tchost.device_key(builtin)], 1, "the PC's own camera: desk 1")
        self.assertEqual(seats[tchost.device_key(on_hub2)], 2, "on desk 2's hub: desk 2")
        seats = tchost.assign_seats(kbds + [loose], 2, (), previous)
        self.assertEqual(seats[tchost.device_key(loose)], 1, 'a loose camera: the first desk with a keyboard and none')
        seats = tchost.assign_seats(kbds + [builtin, loose], 2, (), previous)
        self.assertEqual(seats[tchost.device_key(loose)], 2, 'desk 1 has the built-in one: the loose one is desk 2\'s')
        seats = tchost.assign_seats(kbds + [builtin], 2, [{'desk': 2, 'usb': '1-5'}], previous)
        self.assertEqual(seats[tchost.device_key(builtin)], 2, 'a pin (host.seats) gives the built-in camera to desk 2')
        seats = tchost.assign_seats(kbds[:2] + [loose], 2, (), {tchost.device_key(kbds[0]): 1})
        self.assertEqual(seats[tchost.device_key(loose)], 1)
        usb = tchost.usb_device(dict(on_hub2, bus=1, addr=9))
        self.assertEqual((usb['driver'], usb['hostbus'], usb['hostport'], usb['id']),
                         ('usb-host', 1, '3.4', 'tc-camera-1-3-4'), 'passed whole, as headsets are')

    def test_cameras_found_with_the_fixed_mark(self):
        sysusb = os.path.join(self.root, 'usb')
        self.usb(sysusb, '1-5', [('0e', '01', '00', False), ('0e', '02', '00', False)], removable='fixed')
        self.usb(sysusb, '1-3.4', [('0e', '01', '00', False), ('0e', '02', '00', False), ('01', '01', '00', False),
                                   ('01', '02', '00', False)])
        found = tchost.usb_devices(sysusb)
        self.assertEqual([(d['usb'], d['kind'], d['fixed']) for d in found],
                         [('1-3.4', 'camera', False), ('1-5', 'camera', True)])

    def test_prompts_on_the_screen(self):
        self.assertEqual(tchost.TEXT_PRESS_KEY.format(n=2), 'Desk 2: press any key on the keyboard for this screen.')
        self.assertEqual(tchost.TEXT_PLUG_KEYBOARD.format(n=2), 'Desk 2: plug in a keyboard and mouse for this screen.')
        self.assertEqual(tchost.bar_text(tchost.bar_line(2, tchost.shown('running', tchost.PRESS_KEY), 1920)),
                         tchost.TEXT_PRESS_KEY.format(n=2))
        self.assertEqual(tchost.shown('starting', tchost.PLUG_KEYBOARD), tchost.PLUG_KEYBOARD)
        self.assertEqual(tchost.shown('failed', tchost.PRESS_KEY), 'failed', '"could not start" wins')
        self.assertEqual(tchost.shown('running', ''), 'running')
        self.assertTrue(tchost.bar_shown(tchost.PRESS_KEY))

    def usb(self, sysusb, name, interfaces, removable='removable'):
        base = os.path.join(sysusb, name)
        for i, (klass, sub, proto, net) in enumerate(interfaces):
            here = os.path.join(base, f'{name}:1.{i}')
            write(os.path.join(here, 'bInterfaceClass'), klass)
            write(os.path.join(here, 'bInterfaceSubClass'), sub)
            write(os.path.join(here, 'bInterfaceProtocol'), proto)
            if net:
                os.makedirs(os.path.join(here, 'net', 'wlan0'))
        write(os.path.join(base, 'busnum'), '1')
        write(os.path.join(base, 'devnum'), '9')
        write(os.path.join(base, 'removable'), removable)

    def test_network_dongles_stay_with_the_pc(self):
        # Owner's PCs (18 December 2026): one TP-Link dongle for Wi-Fi and Bluetooth (0bda:c820). Passing it whole
        # would take the PC's Wi-Fi and every desk's network with it.
        sysusb = os.path.join(self.root, 'usb')
        self.usb(sysusb, '1-4', [('e0', '01', '01', False), ('e0', '01', '01', False), ('ff', 'ff', 'ff', True)])
        self.usb(sysusb, '1-5', [('e0', '01', '01', False), ('ff', 'ff', 'ff', False)])   # Wi-Fi driver not loaded
        self.usb(sysusb, '1-6', [('ff', 'ff', '00', True)])                               # USB Ethernet (vendor)
        self.usb(sysusb, '1-7', [('02', '06', '00', False), ('0a', '00', '00', False)])   # USB Ethernet (CDC)
        self.usb(sysusb, '1-8', [('e0', '01', '03', False), ('0a', '00', '00', False)])   # RNDIS
        self.usb(sysusb, '1-3.4', [('e0', '01', '01', False), ('e0', '01', '01', False)])  # Bluetooth only, on a hub
        self.usb(sysusb, '1-14', [('e0', '01', '01', False)], removable='fixed')          # the PC's own Bluetooth
        found = tchost.usb_devices(sysusb)
        self.assertEqual([(d['usb'], d['kind']) for d in found], [('1-3.4', 'bluetooth')])
        self.assertTrue(tchost.usb_stays_with_pc([('e0', '01', '01', False), ('ff', 'ff', 'ff', True)]))
        self.assertFalse(tchost.usb_stays_with_pc([('e0', '01', '01', False)]))

    def test_usb_devices_found_by_interface_class(self):
        sysusb = os.path.join(self.root, 'usb')
        for name, klass, sub, proto, removable in (('1-14', 'e0', '01', '01', 'fixed'), ('1-3.3', '01', '01', '00',
                                                                                         'removable'),
                                                   ('1-2.1', '03', '01', '01', 'removable')):
            base = os.path.join(sysusb, name)
            write(os.path.join(base, f'{name}:1.0', 'bInterfaceClass'), klass)
            write(os.path.join(base, f'{name}:1.0', 'bInterfaceSubClass'), sub)
            write(os.path.join(base, f'{name}:1.0', 'bInterfaceProtocol'), proto)
            write(os.path.join(base, 'busnum'), '1')
            write(os.path.join(base, 'devnum'), '7')
            write(os.path.join(base, 'removable'), removable)
        found = tchost.usb_devices(sysusb)
        self.assertEqual([(d['usb'], d['kind'], d['fixed']) for d in found], [('1-3.3', 'sound', False)],
                         "the PC's own (fixed) Bluetooth is never passed to a desk")

    def test_qmp_arguments(self):
        kbd = dict(dev('keyboard', '1-2.1'), event='event3')
        args = tchost.input_object(2, kbd)
        self.assertEqual(args['qom-type'], 'input-linux')
        self.assertEqual(args['evdev'], '/dev/input/event3')
        self.assertTrue(args['repeat'])
        self.assertEqual(args['grab-toggle'], 'ctrl-scrolllock')
        usb = tchost.usb_device(dict(dev('bluetooth', '1-3.3'), bus=1, addr=7))
        self.assertEqual((usb['driver'], usb['hostbus'], usb['hostport']), ('usb-host', 1, '3.3'))


def dev(kind, usb, name='x'):
    return {'kind': kind, 'usb': usb, 'name': name, 'event': 'event0'}


def usb_chain(port):
    bus, rest = port.split('-', 1)
    parts = rest.split('.')
    return [f"{bus}-{'.'.join(parts[:i])}" for i in range(1, len(parts) + 1)]


class DeskVM(unittest.TestCase):
    ids = tchost.desk_ids(b'k' * 32, 2)

    def command(self, **kw):
        args = dict(mem_mb=3000, cpus=4, slot_device='/dev/sda2', kernel='/run/live/medium/vmlinuz',
                    initrd='/run/live/medium/initrd.img', line='boot=live tc_desk=2', disk='/d/desk2.img', ids=self.ids,
                    gl=False, agent='/run/thinclient/host/desk2.agent', qmp='/run/thinclient/host/desk2.qmp',
                    audio=False)
        args.update(kw)
        return tchost.qemu_command(2, **args)

    def test_the_same_system_read_only_and_its_own_disk(self):
        cmd = ' '.join(self.command())
        self.assertIn('file=/dev/sda2,format=raw,if=none,id=system,readonly=on', cmd)
        self.assertIn('file=/d/desk2.img,format=raw', cmd)
        self.assertIn(f"serial={self.ids['disk_serial']}", cmd)
        self.assertIn('-kernel /run/live/medium/vmlinuz', cmd)

    def test_devices_user_sandbox_and_no_sound_without_drivers(self):
        cmd = self.command()
        joined = ' '.join(cmd)
        for needed in ('virtio-vga', 'virtio-keyboard-pci', 'virtio-mouse-pci', 'virtio-net-pci',
                       'free-page-reporting=on', 'qemu-xhci', 'name=in.unformat.desk', 'accel=kvm',
                       'user=tcdesk2', '-sandbox', 'full-screen=on', 'gl=off'):
            self.assertIn(needed, joined)
        self.assertNotIn('-audiodev', cmd)
        self.assertIn('-audiodev', self.command(audio=True))
        self.assertIn('virtio-vga-gl', self.command(gl=True))
        self.assertEqual(cmd[cmd.index('-name') + 1], 'desk-2,process=thinclient-desk-2')
        self.assertNotIn('hostfwd', joined, 'without a LocalSend port nothing of the desk is reachable through the host')
        # LocalSend for desks (P326 with P281): only the desk's LocalSend port, from the PC's port for this desk
        forwarded = self.command(localsend_port=53319)
        self.assertEqual(forwarded[forwarded.index('-netdev') + 1],
                         'user,id=net0,ipv6=off,hostfwd=tcp:0.0.0.0:53319-:53317')
        self.assertEqual(' '.join(forwarded).count('hostfwd'), 1)
        self.assertEqual(tchost.localsend_ports(tcsettings.DEFAULTS['host'], 2), {'1': 53318, '2': 53319})
        host_text = (RFS / 'usr/local/sbin/thinclient-host').read_text(encoding='utf-8')
        self.assertIn("localsend_ports=tchost.localsend_ports(cfg, desks)", host_text)
        self.assertIn("localsend_port=int((info.get('localsend_ports') or {}).get(str(desk)) or 0)", host_text)
        # PP23's correction (owner, 18 December 2026): only the devices named; no VAPIC, 9p, SD card, smart card,
        # USB redirection, guest agent or other audio
        self.assertEqual(cmd[cmd.index('-global') + 1], 'kvm-apic.vapic=false')
        self.assertIn('-nodefaults', cmd)
        for absent in ('virtfs', '9p', 'sdhci', 'usb-ccid', 'usb-redir', 'qxl', 'guest-agent', 'qga', 'pipewire', 'pa,',
                       'spice', 'vhost-user'):
            self.assertNotIn(absent, ' '.join(self.command(audio=True, gl=True, bt='/run/b.sock')))
        self.assertEqual(cmd[cmd.index('-serial') + 1], 'none', 'no console on a real thin client')
        test = self.command(console_log='/run/thinclient/host/desk2-console.log')
        self.assertEqual(test[test.index('-serial') + 1], 'file:/run/thinclient/host/desk2-console.log')

    def test_kernel_line_keeps_options_and_drops_how_the_host_started(self):
        line = tchost.desk_cmdline('BOOT_IMAGE=/vmlinuz boot=live live-media=/dev/disk/by-label/TC_A tc_slot=A '
                                   'tc_esp=1234 tc_boot=current tc_loader=sd toram panic=10 tc_mode=install '
                                   'console=tty1', 2, False)
        words = line.split()
        for gone in ('tc_slot=A', 'tc_esp=1234', 'toram', 'tc_mode=install', 'BOOT_IMAGE=/vmlinuz'):
            self.assertNotIn(gone, words)
        for kept in ('panic=10', 'console=tty1', 'boot=live', 'live-media=/dev/vda', 'tc_desk=2', 'tc_desk_gl=0'):
            self.assertIn(kept, words)
        self.assertEqual(words.count('boot=live'), 1)

    def test_identities_are_stable_and_each_desks_own(self):
        again = tchost.desk_ids(b'k' * 32, 2)
        other = tchost.desk_ids(b'k' * 32, 1)
        self.assertEqual(again, self.ids)
        for key in self.ids:
            self.assertNotEqual(self.ids[key], other[key])
        self.assertTrue(self.ids['mac'].startswith('02:'), 'locally administered')
        self.assertNotEqual(tchost.desk_ids(b'j' * 32, 2)['uuid'], self.ids['uuid'], 'another PC: other IDs')

    def test_desk_disk(self):
        cmds = tchost.desk_disk_commands('/d/desk1.img.new')
        self.assertEqual(cmds[0], ['truncate', '-s', f'{tchost.DESK_DISK_MB}M', '/d/desk1.img.new'])
        self.assertIn('1:TC_DATA', cmds[1])
        self.assertIn('2:TC_VAULT', cmds[1])
        self.assertIn('offset=1048576', cmds[2])

    def test_desks_partition_in_free_space(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'disk.img')
            own_device.gpt_image(path, ['TC_EFI', 'TC_A'], sectors=2048 * 64)
            free, at = tchost.desks_free(path, 512)
            self.assertGreater(free, 50 * tchost.MIB)
            self.assertEqual(at % 2048, 0, 'on a MiB boundary')
            cmd = tchost.desks_partition_command(path, at, 512)
            self.assertEqual(cmd[0], 'sgdisk')
            self.assertIn('--change-name=0:TC_DESKS', cmd)
            write(os.path.join(tmp, 'mbr.img'), 'x' * 4096)
            self.assertEqual(tchost.desks_free(os.path.join(tmp, 'mbr.img'), 512), (None, None))


class NewPartition(unittest.TestCase):
    def test_a_partition_added_to_a_disk_in_use_is_found_by_where_it_starts(self):
        # partx adds it without its GPT name (virtual PC, 18 December 2026): found by its start sector instead.
        with tempfile.TemporaryDirectory() as tmp:
            for name, start in (('vda1', '2048'), ('vda8', '13125632')):
                write(os.path.join(tmp, 'vda', name, 'start'), start)
            old = host_cli.tcown.SYS_BLOCK
            try:
                host_cli.tcown.SYS_BLOCK = tmp
                self.assertEqual(host_cli.partition_at('/dev/vda', 13125632), '/dev/vda8')
                self.assertEqual(host_cli.partition_at('/dev/vda', 99), '')
            finally:
                host_cli.tcown.SYS_BLOCK = old


class Screen(unittest.TestCase):
    def test_agreed_texts_exactly(self):
        self.assertEqual(tchost.TEXT_STARTING.format(n=2), 'Desk 2 is starting…')
        self.assertEqual(tchost.TEXT_FAILED.format(n=2),
                         'Desk 2 could not start. The other desks keep working. Restart the PC, or tell IT.')
        self.assertEqual(tchost.TEXT_SUGGEST,
                         'This PC can run more desks. Ask your administrator to install the thin client on it.')
        self.assertEqual(tchost.TEXT_THIS_PC, 'This PC')

    def test_host_screen_takes_no_input_and_puts_each_desk_on_its_monitor(self):
        text = tchost.sway_config({1: 'DP-1', 2: 'HDMI-A-1'}, {'DP-1': (2560, 1440)})
        self.assertIn('input * events disabled', text)
        self.assertIn('workspace desk2 output HDMI-A-1', text)
        self.assertIn('for_window [title="^QEMU \\(desk-2\\)"] move container to workspace desk2, fullscreen enable',
                      text)
        self.assertIn('height 1440', text)
        self.assertIn('height 1080', text, 'an unknown mode: 1080')
        self.assertIn('status_command /usr/local/sbin/thinclient-host bar 2 1920', text)
        self.assertNotIn('bindsym', text)
        self.assertNotIn('mode overlay', text, 'bars are hidden until the host shows a text')

    def test_bar_text_fits_narrow_monitors(self):
        # owner, 18 December 2026: the desk prompt was cut off on narrower screens; the agreed words stay, the size fits
        for state, template in ((tchost.PRESS_KEY, tchost.TEXT_PRESS_KEY), (tchost.PLUG_KEYBOARD, tchost.TEXT_PLUG_KEYBOARD),
                                ('starting', tchost.TEXT_STARTING), ('failed', tchost.TEXT_FAILED)):
            text = template.format(n=4)
            for width in (640, 800, 1024, 1280, 1366, 1920, 2560, 3840):
                line = tchost.bar_line(4, state, width)
                block = json.loads(line[:-1])[0]
                self.assertEqual(tchost.bar_text(line), text, 'the agreed text, word for word')
                self.assertEqual((block['markup'], block['min_width'], block['align']), ('pango', width, 'center'))
                points = tchost.bar_points(text, width)
                self.assertGreaterEqual(points, tchost.BAR_POINTS_MIN)
                self.assertLessEqual(points, tchost.BAR_POINTS_MAX)
                self.assertIn(f'size="{points * 1024}"', block['full_text'])
                if points > tchost.BAR_POINTS_MIN:   # fits: at most 90% of the width at 0.6 em a character
                    self.assertLessEqual(len(text) * 0.6 * points * 96 / 72, width * 0.9 + 1, (state, width))
        self.assertEqual(tchost.bar_points(tchost.TEXT_PRESS_KEY.format(n=1), 1920), 28, 'wide monitors as before')
        self.assertLess(tchost.bar_points(tchost.TEXT_PRESS_KEY.format(n=1), 1024), 28, 'a 1024-wide monitor: smaller')

    def test_bar_shows_only_the_agreed_texts(self):
        self.assertEqual(tchost.bar_text(tchost.bar_line(2, 'starting', 1920)), 'Desk 2 is starting…')
        failed = json.loads(tchost.bar_line(3, 'failed', 1920)[:-1])[0]
        self.assertEqual(tchost.bar_text(json.dumps([failed])), tchost.TEXT_FAILED.format(n=3))
        self.assertEqual((failed['min_width'], failed['align']), (1920, 'center'))
        for state in ('running', 'off', 'asleep', 'paused'):
            self.assertEqual(json.loads(tchost.bar_line(1, state, 1920)[:-1]), [])
            self.assertFalse(tchost.bar_shown(state))
        self.assertTrue(tchost.bar_shown('starting'))


class Channel(unittest.TestCase):
    def test_a_desk_hands_the_host_nothing_but_its_version_and_ready(self):
        # The PC joins too (owner, 17 December 2026): the host has its own settings and update address; a desk's
        # settings, update address or anything else are never taken from it.
        for kind, value in (('host', {'desks_max': 3}), ('update', {'update_url': 'https://u.example.com/'}),
                            ('report', 'x'), ('evil', 1)):
            for desk in (1, 2):
                self.assertIsNone(tchost.parse_agent_line(json.dumps({kind: value}), desk))
        self.assertEqual(tchost.parse_agent_line(json.dumps({'hello': {'version': '20261218-x'}}), 2),
                         ('hello', '20261218-x'))

    def test_every_desk_says_ready(self):
        self.assertEqual(tchost.parse_agent_line('{"ready": true}', 3), ('ready', True))
        self.assertEqual(tchost.parse_agent_line('{"stopping": true}', 2), ('stopping', True))
        self.assertIsNone(tchost.parse_agent_line('{"ready": 1}', 3))
        self.assertIsNone(tchost.parse_agent_line('not json', 1))
        self.assertIsNone(tchost.parse_agent_line('x' * (tchost.AGENT_LINE_MAX + 1), 1))
        self.assertEqual(tchost.agent_message('ready', True), b'{"ready":true}\n')

    def test_desk_side(self):
        self.assertEqual(desk_cli.env_text('tc_desk=2 tc_desk_gl=0'),
                         'WLR_NO_HARDWARE_CURSORS=1\nWLR_RENDERER=pixman\n')
        self.assertEqual(desk_cli.env_text('tc_desk=2 tc_desk_gl=1'), 'WLR_NO_HARDWARE_CURSORS=1\n')

    def test_labels(self):
        old_mode, old_line = tchost.MODE_FILE, tchost.CMDLINE
        with tempfile.TemporaryDirectory() as tmp:
            try:
                tchost.MODE_FILE = os.path.join(tmp, 'mode.json')
                tchost.CMDLINE = os.path.join(tmp, 'cmdline')
                write(tchost.CMDLINE, 'boot=live tc_desk=3')
                self.assertEqual(desk_cli.label_text(), '', 'in the Desk page\'s user menu since 20 December 2026')
                write(tchost.CMDLINE, 'boot=live tc_slot=A')
                self.assertEqual(desk_cli.label_text(), '', 'one desk on the PC: no label')
                write(tchost.MODE_FILE, json.dumps({'mode': 'host'}))
                self.assertEqual(desk_cli.label_text(), 'This PC', "a host's own page")
            finally:
                tchost.MODE_FILE, tchost.CMDLINE = old_mode, old_line


class Priorities(unittest.TestCase):
    def test_slices_in_the_owners_order(self):
        weights = []
        for n in range(1, 5):
            s = unit(f'thinclient-host-desk{n}.slice')
            weights.append(int(s['Slice']['CPUWeight']))
            self.assertEqual(s['Slice']['CPUWeight'], s['Slice']['IOWeight'])
        self.assertEqual(weights, sorted(weights, reverse=True))
        self.assertEqual(len(set(weights)), 4)
        self.assertFalse((UNITS / 'thinclient-host-build.slice').exists(), "the build VM has P279's own slice")
        self.assertTrue((UNITS / 'thinclient-host.slice').exists())

    def test_memory_protection_and_oom_order(self):
        self.assertEqual(tchost.slice_properties(1, 3000), ['CPUWeight=1000', 'IOWeight=1000', 'MemoryLow=3000M'])
        self.assertEqual(tchost.slice_properties(2, 3000)[2], 'MemoryLow=1500M')
        self.assertEqual(tchost.slice_properties(3, 3000)[2], 'MemoryLow=0M')
        self.assertEqual(tchost.DESK_OOM[1], min(tchost.DESK_OOM.values()))
        self.assertLess(max(tchost.DESK_OOM.values()), 1000, 'the build VM (1000) is ended first')

    def test_desk_unit(self):
        d = unit('thinclient-desk@.service')
        self.assertEqual(d['Service']['Slice'], 'thinclient-host-desk%i.slice')
        self.assertEqual(d['Service']['ExecStart'], '/usr/local/sbin/thinclient-host desk %i')
        self.assertEqual(d['Unit']['StartLimitBurst'], '3')
        self.assertNotIn('Install', d, 'started by the host service only')
        self.assertNotIn('ProtectHome', d['Service'], "it would hide /run/user, the host screen's Wayland socket")
        screen = (UNITS / 'thinclient-host-screen.service').read_text(encoding='utf-8')
        self.assertIn('Environment=WLR_RENDERER_ALLOW_SOFTWARE=1', screen)
        self.assertNotIn('kiosk-test.env', screen, 'the processor-only renderer drives one graphics card only')

    def test_firewall_keeps_desks_off_the_pc(self):
        rules = tchost.firewall_rules([991, 992])
        self.assertIn('meta skuid 991 jump desk', rules)
        self.assertIn('fib daddr type local reject', rules)
        self.assertIn('ip daddr 127.0.0.53 udp dport 53 accept', rules)
        self.assertLess(rules.index('127.0.0.53'), rules.index('fib daddr type local'))


class HostJoinsToo(unittest.TestCase):
    """Owner, 17 December 2026: "The PC joins too". Until the PC itself has its enrolment and approval, monitor 1 shows
    its own page (the kiosk, "This PC") and no desk starts."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.paths = dict(enrol_flag=os.path.join(t, 'enrol-needed'), approval_flag=os.path.join(t, 'approval-needed'),
                          joined_file=os.path.join(t, 'tailnet-ip'), tailnet_conf=os.path.join(t, 'tailnet.json'))

    def tearDown(self):
        self.tmp.cleanup()

    def ready(self, joined_before=False):
        return tchost.host_ready(joined_before, **self.paths)

    def test_a_new_pc_waits_for_its_own_approval(self):
        self.assertFalse(self.ready())
        write(self.paths['enrol_flag'], '')
        self.assertFalse(self.ready(joined_before=True), 'its enrolment is needed again')
        os.unlink(self.paths['enrol_flag'])
        write(self.paths['approval_flag'], '')
        self.assertFalse(self.ready(joined_before=True), 'its approval ran out')
        os.unlink(self.paths['approval_flag'])
        write(self.paths['joined_file'], '100.64.0.5\n')
        self.assertTrue(self.ready())

    def test_an_installed_pc_that_joined_before_starts_its_desks_at_once(self):
        self.assertTrue(self.ready(joined_before=True))

    def test_settings_without_a_private_network(self):
        write(self.paths['tailnet_conf'], json.dumps({'login_server': ''}))
        self.assertTrue(self.ready())
        write(self.paths['tailnet_conf'], json.dumps({'login_server': 'https://vpn.example.com'}))
        self.assertFalse(self.ready())

    def test_kiosk_and_screen_conditions(self):
        old = (tchost.MODE_FILE, tchost.ENROL_FLAG, tchost.APPROVAL_FLAG, tchost.JOINED_FILE, tchost.TAILNET_CONF)
        try:
            tchost.MODE_FILE = os.path.join(self.tmp.name, 'mode.json')
            tchost.ENROL_FLAG, tchost.APPROVAL_FLAG = self.paths['enrol_flag'], self.paths['approval_flag']
            tchost.JOINED_FILE, tchost.TAILNET_CONF = self.paths['joined_file'], self.paths['tailnet_conf']
            # host_ready's defaults were bound at import: the module's own functions read the patched names
            self.assertEqual(host_cli.cmd_kiosk_allowed(), 0, 'no mode: the kiosk runs')
            write(tchost.MODE_FILE, json.dumps({'mode': 'native'}))
            self.assertEqual(host_cli.cmd_kiosk_allowed(), 0)
            self.assertEqual(host_cli.cmd_screen_allowed(), 1)
            write(tchost.MODE_FILE, json.dumps({'mode': 'host', 'joined_before': True}))
            self.assertEqual(host_cli.cmd_kiosk_allowed(), 1, 'a host that joined before: the host screen')
            self.assertEqual(host_cli.cmd_screen_allowed(), 0)
            write(tchost.MODE_FILE, json.dumps({'mode': 'host', 'joined_before': False}))
            self.assertEqual(host_cli.cmd_kiosk_allowed(), 0, 'a new host: its own page first ("This PC")')
            self.assertEqual(host_cli.cmd_screen_allowed(), 1)
        finally:
            (tchost.MODE_FILE, tchost.ENROL_FLAG, tchost.APPROVAL_FLAG, tchost.JOINED_FILE, tchost.TAILNET_CONF) = old


class Units(unittest.TestCase):
    def test_kiosk_and_power_conditions(self):
        kiosk = (UNITS / 'thinclient-kiosk.service').read_text(encoding='utf-8')
        self.assertIn('ExecCondition=/usr/local/sbin/thinclient-host kiosk-allowed', kiosk)
        self.assertIn('EnvironmentFile=-/run/thinclient/desk.env', kiosk)
        self.assertIn('ExecCondition=/usr/local/sbin/thinclient-host is-native',
                      (UNITS / 'thinclient-power.service').read_text(encoding='utf-8'))

    def test_mode_first_then_screen_and_host(self):
        mode = unit('thinclient-host-mode.service')
        for after in ('thinclient-kiosk.service', 'thinclient-host-screen.service', 'thinclient-host.service'):
            self.assertIn(after, mode['Unit']['Before'])
        self.assertEqual(unit('thinclient-host.service')['Service']['ExecCondition'],
                         '/usr/local/sbin/thinclient-host is-host')
        screen = unit('thinclient-host-screen.service')
        self.assertEqual(screen['Service']['ExecCondition'], '/usr/local/sbin/thinclient-host screen-allowed')
        self.assertEqual(screen['Service']['User'], 'tchost')
        self.assertNotIn('thinclient-kiosk.service', screen['Unit']['Conflicts'],
                         'a kiosk restart by the settings service must never stop the host screen')
        self.assertNotIn('Install', screen, 'never pulled in beside the kiosk at start: the host service starts it')
        for name in ('thinclient-desk.service', 'thinclient-desk-env.service'):
            self.assertEqual(unit(name)['Unit']['ConditionKernelCommandLine'], 'tc_desk')

    def test_good_mark_waits_for_desk_1(self):
        text = (UNITS / 'thinclient-stick-good.service.d' / 'p281-host.conf').read_text(encoding='utf-8')
        self.assertIn('ExecStartPre=/usr/local/sbin/thinclient-host wait-ready', text)

    def test_desk_vms_skip_every_slot_unit(self):
        # A desk's kernel line has no tc_slot: the stick's update, good mark, boot files and install drive never run
        # inside a desk (the host does them for the one system every desk shares).
        for name in ('thinclient-stick-update.timer', 'thinclient-stick-good.timer', 'thinclient-stick-boot.timer',
                     'thinclient-stick-install.timer'):
            self.assertIn('ConditionKernelCommandLine=tc_slot', (UNITS / name).read_text(encoding='utf-8'))
        self.assertNotIn('tc_slot', tchost.desk_cmdline('tc_slot=A', 1, False))

    def test_customize_enables_and_creates_users(self):
        text = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        for needed in ('thinclient-host-mode.service', 'thinclient-host.service',
                       'thinclient-desk-env.service', 'thinclient-desk.service', 'tcdesk$n', ' tchost'):
            self.assertIn(needed, text)
        # P303: QEMU's checks and trims are package-only work, in the cached base (stage 1)
        text = (MODULE / 'customize-base.sh').read_text(encoding='utf-8')
        self.assertIn('qemu-system-x86_64', text)
        self.assertNotIn('enable thinclient-host-screen', text)
        # PP23's correction: QEMU's unused parts are taken out of the image, the ones the desks use are checked
        for gone in ('audio-pipewire', 'audio-pa', 'audio-jack', 'hw-usb-redirect', 'hw-usb-smartcard', 'ui-sdl',
                     'qemu-bridge-helper', 'vhost-user-gpu'):
            self.assertIn(gone, text[text.index('for m in audio-pipewire'):text.index('for m in audio-alsa')])
        kept = text[text.index('for m in audio-alsa'):]
        for needed in ('audio-alsa', 'ui-gtk', 'ui-opengl', 'hw-usb-host', 'hw-display-virtio-vga-gl'):
            self.assertIn(needed, kept[:kept.index('done')])
        self.assertIn('qemu-system-gui', tc.CORE_PACKAGES)
        self.assertIn('qemu-system-x86', tc.CORE_PACKAGES)

    def test_desk_label_in_the_kiosks_sway(self):
        text = (RFS / 'usr/share/thinclient/sway/config').read_text(encoding='utf-8')
        self.assertIn('status_command /usr/local/sbin/thinclient-desk label', text)
        self.assertIn('exec /usr/local/sbin/thinclient-desk show-label', text)
        block = text[text.index('id desk'):text.index('status_command /usr/local/sbin/thinclient-desk label')]
        self.assertIn('mode invisible', block, 'hidden on a PC that is not a desk VM')

    def test_first_start_page_line(self):
        text = (RFS / 'usr/local/sbin/thinclient-enrol').read_text(encoding='utf-8')
        self.assertIn('<p id=more hidden>' + tchost.TEXT_SUGGEST + '</p>', text)
        self.assertIn("$('more').hidden=!d.more_desks", text)
        self.assertIn("'more_desks': os.path.exists(MORE_DESKS)", text)

    def test_support_report_has_the_desks_section(self):
        text = (RFS / 'usr/local/sbin/thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("'/usr/local/sbin/thinclient-host', 'report'", text)
        self.assertIn("'thinclient-desk@*'", text)


class DesksStartSooner(unittest.TestCase):
    """Desks start faster (owner, 21 December 2026): the host looks for its screen every SCREEN_TICK while the desks
    wait for it."""

    def host(self, **info):
        host = object.__new__(host_cli.Host)
        host.info, host.ready_host = dict(info), False
        host.report_text_maybe = lambda: None
        return host

    def test_a_quick_look_only_while_the_screen_is_starting(self):
        host = self.host(mode=tchost.HOST)
        self.assertLess(host_cli.SCREEN_TICK, host_cli.TICK)
        host.ready_host = True
        host.host_round, host.screen_up = (lambda: True), (lambda: False)
        host.round()
        self.assertTrue(host.screen_wait, 'set up, screen still starting: look again soon')
        host.ready_host = False
        host.host_round = lambda: False
        host.round()
        self.assertFalse(host.screen_wait, "the PC's own page is shown: the usual pace")
        self.assertIn("next_round = time.monotonic() + (SCREEN_TICK if getattr(self, 'screen_wait', False) else TICK)",
                      (RFS / 'usr/local/sbin/thinclient-host').read_text(encoding='utf-8'))

    def test_no_system_copy_any_more(self):
        # Owner, 23 December 2026: the desks' system copied into memory was for desks next to Windows only.
        for name in ('system_early', '_system_early', 'system_ready'):
            self.assertFalse(hasattr(host_cli.Host, name), name)
        self.assertFalse(hasattr(host_cli, 'desk_system'))


class KeyPress(unittest.TestCase):
    """The host's side of binding by a key press (owner, 18 December 2026): the asking desk's prompt, a key on a free
    keyboard binds it and its hub to that desk, a bound keyboard is never read, the next desk asks."""

    def setUp(self):
        import struct
        self.struct = struct
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = (host_cli.RUN, host_cli.swaymsg, tchost.DESKS_MOUNT)
        host_cli.RUN = self.tmp.name
        tchost.DESKS_MOUNT = os.path.join(self.tmp.name, 'desks')
        os.makedirs(tchost.DESKS_MOUNT)
        host_cli.swaymsg = lambda *words: None
        self.addCleanup(self.restore)
        host = object.__new__(host_cli.Host)
        host.desks, host.laptop, host.cfg = 2, False, {'seats': []}
        host.want = {1: 'run', 2: 'run'}
        host.outputs = {1: 'DP-1', 2: 'HDMI-A-1'}
        host.seats, host.asking, host.wake, host.hint_due = {}, None, {}, {}
        host.pass_devices = lambda: None
        host.wake_fds = lambda: None
        host.start = lambda desk: host.want.__setitem__(desk, 'run')
        self.kbd_a = dict(dev('keyboard', '1-2.1'), event='event3')
        self.mouse_a = dict(dev('mouse', '1-2.2'), event='event4')
        self.kbd_b = dict(dev('keyboard', '1-3.1'), event='event5')
        host.devices = [self.kbd_a, self.mouse_a, self.kbd_b]
        host.seats = tchost.assign_seats(host.devices, 2)
        self.host = host

    def restore(self):
        host_cli.RUN, host_cli.swaymsg, tchost.DESKS_MOUNT = self.old

    def press(self, kbd):
        r, w = os.pipe()
        self.addCleanup(os.close, r)
        os.write(w, self.struct.pack('<qqHHi', 0, 0, tchost.EV_KEY, 30, 1))
        os.close(w)
        self.host.wake = {r: (f"/dev/input/{kbd['event']}", None)}
        self.host.wake_readable(r)

    def test_a_key_binds_to_the_asking_desk_then_the_next_asks(self):
        host = self.host
        host.prompts()
        self.assertEqual(host.asking, 1)
        self.assertEqual(host_cli.read_prompt(1), tchost.PRESS_KEY)
        self.assertEqual(host_cli.read_prompt(2), '', 'one desk asks at a time')
        self.press(self.kbd_b)                                   # the person at desk 1's screen uses keyboard B
        self.assertEqual(host.seats[tchost.device_key(self.kbd_b)], 1)
        self.assertEqual(host.asking, 2)
        self.assertEqual(host_cli.read_prompt(1), '')
        self.assertEqual(host_cli.read_prompt(2), tchost.PRESS_KEY)
        self.press(self.kbd_b)                                   # bound already: ignored, desk 2 keeps asking
        self.assertEqual(host.seats[tchost.device_key(self.kbd_b)], 1)
        self.assertEqual(host.asking, 2)
        self.press(self.kbd_a)
        self.assertEqual(host.seats[tchost.device_key(self.kbd_a)], 2)
        self.assertEqual(host.seats[tchost.device_key(self.mouse_a)], 2, 'its hub follows')
        self.assertIsNone(host.asking)
        self.assertEqual(host_cli.read_prompt(2), '')
        kept = tchost.read_json(os.path.join(tchost.DESKS_MOUNT, host_cli.SEATS_KEPT))
        self.assertEqual(kept[tchost.device_key(self.kbd_a)], 2, 'kept on TC_DESKS for the next start')

    def test_no_free_keyboard_asks_to_plug_one_in(self):
        host = self.host
        host.devices = [self.kbd_a, self.mouse_a]
        host.seats = tchost.assign_seats(host.devices, 2)      # one keyboard: desk 1 by itself
        host.prompts()
        self.assertEqual(host.asking, 2)
        self.assertEqual(host_cli.read_prompt(2), tchost.PLUG_KEYBOARD)
        self.assertEqual(host_cli.shown(2), tchost.PLUG_KEYBOARD)

    def test_an_asleep_desk_asks_and_a_key_starts_it(self):
        host = self.host
        host.want[1] = 'asleep'
        host.prompts()
        self.assertEqual(host.asking, 1)
        self.press(self.kbd_a)
        self.assertEqual(host.want[1], 'run')


class Cli(unittest.TestCase):
    def test_is_native_when_the_mode_is_unknown_or_native(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = tchost.MODE_FILE
            try:
                tchost.MODE_FILE = os.path.join(tmp, 'mode.json')
                self.assertEqual(host_cli.cmd_is(tchost.NATIVE), 0)
                self.assertEqual(host_cli.cmd_is(tchost.HOST), 1)
                write(tchost.MODE_FILE, json.dumps({'mode': 'host'}))
                self.assertEqual(host_cli.cmd_is(tchost.NATIVE), 1)
                self.assertEqual(host_cli.cmd_is(tchost.HOST), 0)
                write(tchost.MODE_FILE, json.dumps({'mode': 'desk'}))
                self.assertEqual(host_cli.cmd_is(tchost.NATIVE), 0, 'a desk VM runs its kiosk')
            finally:
                tchost.MODE_FILE = old

    def test_report(self):
        cfg = copy.deepcopy(tcsettings.DEFAULTS['host'])
        text = tchost.report(tchost.HOST, 'ok', dict(GOOD), cfg, 2, {1: 'running', 2: 'off'},
                             {'keyboard|1-2.1|x': 1}, {1: 'DP-1'}, 3000)
        self.assertIn('desk 1: running; monitor DP-1; devices: keyboard|1-2.1|x', text)
        self.assertIn('desk 2: off; monitor (none)', text)



class ReportFile(unittest.TestCase):
    """The host's report file is rewritten at once when what it shows changes (virtual-PC round of 18 December 2026:
    "not taken yet (no desk has asked)" minutes after the desks had borrowed the PC's Bluetooth, and only the mode line
    in the first 4 minutes), else every REPORT_SECONDS."""

    def test_rewritten_when_the_bluetooth_or_the_keyboards_change(self):
        import time
        host = object.__new__(host_cli.Host)
        host.bt = host_cli.tcbt.Broker(120)
        host.bt_share = type('Share', (), {'ctl': None, 'error': '', 'stats': {}})()
        host.asking, host.ready_host, host.seats = 1, True, {}
        host.last_report, host.report_mark = time.monotonic(), None
        written = []
        host.report_text = lambda: written.append(1)
        host.report_text_maybe()
        self.assertEqual(len(written), 1, 'at the start')
        host.report_text_maybe()
        self.assertEqual(len(written), 1, 'nothing changed: not again before REPORT_SECONDS')
        host.bt_share.ctl = object()
        host.bt.want(1)
        host.report_text_maybe()
        self.assertEqual(len(written), 2, 'the Bluetooth taken and lent to desk 1')
        host.bt.done(1)
        host.report_text_maybe()
        self.assertEqual(len(written), 3, 'taken back')
        host.seats = {'keyboard|1-2.1|x': 1}
        host.asking = None
        host.report_text_maybe()
        self.assertEqual(len(written), 4, 'a keyboard bound')
        host.last_report -= host_cli.REPORT_SECONDS + 1
        host.report_text_maybe()
        self.assertEqual(len(written), 5, 'and every REPORT_SECONDS')


class KvmHasItsChance(unittest.TestCase):
    """Virtual-PC round of 19 December 2026: one start decided "no virtualization" 44 s in, the same PC's next start
    ran two desks: the mode was decided before the processor's kvm module had loaded. "No" is now said only after the
    module had its chance, within fixed bounds, and at once when the processor has neither flag."""
    INTEL = 'flags\t\t: fpu vme de pse vmx smx est\n'
    AMD = 'flags\t\t: fpu vme svm sse4a\n'
    PLAIN = 'flags\t\t: fpu vme de pse sse2\n'

    def check(self, cpuinfo, appears_after=None, modprobe=0, at_start=False):
        """kvm_present on a fake PC: /dev/kvm appears after that many looks (None: never)."""
        seen = {'looks': 0, 'now': 0.0, 'slept': 0.0}
        calls = []

        def exists():
            seen['looks'] += 1
            return at_start or (appears_after is not None and seen['looks'] > appears_after)

        def run(command, timeout):
            calls.append((command, timeout))
            return modprobe if command[0] == 'modprobe' else 0

        def sleep(seconds):
            seen['slept'] += seconds
            seen['now'] += seconds

        got = tchost.kvm_present(cpuinfo, exists=exists, run=run, sleep=sleep, clock=lambda: seen['now'])
        return got, calls, seen['slept']

    def test_there_already_nothing_is_run(self):
        self.assertEqual(self.check(self.INTEL, at_start=True), (True, [], 0.0))
        self.assertEqual(self.check(self.PLAIN, at_start=True), (True, [], 0.0))

    def test_no_flag_is_no_at_once(self):
        self.assertEqual(self.check(self.PLAIN), (False, [], 0.0), 'no module loaded, no wait')
        self.assertEqual(self.check(''), (False, [], 0.0), 'cpuinfo not read: nothing to wait for')

    def test_the_module_of_the_processor_is_loaded(self):
        got, calls, slept = self.check(self.INTEL, appears_after=1)
        self.assertTrue(got, 'kvm_intel had not loaded yet: loaded here, /dev/kvm is there')
        self.assertEqual(calls, [(['modprobe', '-q', 'kvm_intel'], tchost.KVM_MODPROBE_SECONDS)])
        self.assertEqual(slept, 0.0)
        got, calls, _ = self.check(self.AMD, appears_after=1)
        self.assertTrue(got)
        self.assertEqual(calls[0][0], ['modprobe', '-q', 'kvm_amd'])

    def test_switched_off_in_the_firmware_is_no_at_once(self):
        got, calls, slept = self.check(self.INTEL, modprobe=1)
        self.assertFalse(got)
        self.assertEqual([c[0][0] for c in calls], ['modprobe'], 'the kernel refused the module: no settle, no wait')
        self.assertEqual(slept, 0.0)

    def test_a_late_device_is_waited_for_within_the_bounds(self):
        got, calls, slept = self.check(self.INTEL, appears_after=6)
        self.assertTrue(got, '/dev/kvm came a moment after the module')
        self.assertEqual(calls[1], (['udevadm', 'settle', f'--timeout={tchost.KVM_SETTLE_SECONDS}',
                                     f'--exit-if-exists={tchost.KVM}'], tchost.KVM_SETTLE_SECONDS + 5))
        self.assertLess(slept, tchost.KVM_WAIT_SECONDS)
        got, calls, slept = self.check(self.INTEL)
        self.assertFalse(got, 'never came')
        self.assertEqual([c[0][0] for c in calls], ['modprobe', 'udevadm'])
        self.assertAlmostEqual(slept, tchost.KVM_WAIT_SECONDS, delta=tchost.KVM_WAIT_STEP)
        got, calls, slept = self.check(self.INTEL, modprobe=None)
        self.assertFalse(got, 'modprobe could not be run or did not end: the same bounded wait, then no')
        self.assertEqual([c[0][0] for c in calls], ['modprobe', 'udevadm'])
        self.assertLessEqual(tchost.KVM_MODPROBE_SECONDS + tchost.KVM_SETTLE_SECONDS + 5 + tchost.KVM_WAIT_SECONDS, 60,
                             'well inside the unit\'s TimeoutStartSec')
        self.assertGreaterEqual(int(unit('thinclient-host-mode.service')['Service']['TimeoutStartSec']), 120)

    def test_the_mode_and_check_pc_use_this_check(self):
        host = (RFS / 'usr/local/sbin/thinclient-host').read_text(encoding='utf-8')
        self.assertIn("'kvm': tchost.kvm_present()", host)
        with mock.patch.object(tchost, 'kvm_present', return_value=True) as present, \
                mock.patch.object(host_cli.tcown, 'own_disk', return_value=''), \
                mock.patch.object(tchost, 'outputs', return_value=[]), \
                mock.patch.object(host_cli.time, 'sleep'):
            self.assertIs(host_cli.facts()['kvm'], True)
        present.assert_called_once_with()
        self.assertIn('tchost.kvm_present(', (RFS / 'usr/local/sbin/thinclient-check-pc').read_text(encoding='utf-8'))

    def test_the_reason_text_is_unchanged(self):
        self.assertEqual(tchost.decide(copy.deepcopy(tcsettings.DEFAULTS['host']), dict(GOOD, kvm=False))[1],
                         'no virtualization on this PC (/dev/kvm is missing: VT-x/AMD-V off in the firmware, or none)')


class KeptSettingsAreLogged(unittest.TestCase):
    """Virtual-PC round of 19 December 2026: on a PC that runs one desk the kept copy on TC_DESKS was updated, but
    "new host settings kept" never reached the journal. The keep step says its line in both modes, once per change."""
    LINE = 'new host settings kept (the number of desks and their memory apply at the next start)'

    def keep(self, tmp, line):
        said = []
        write(os.path.join(tmp, 'cmdline'), line)
        with mock.patch.object(host_cli, 'log', lambda *a: said.append(' '.join(str(x) for x in a))), \
                mock.patch.object(host_cli, 'HOST_FILE', os.path.join(tmp, 'host.json')), \
                mock.patch.object(tchost, 'DESKS_MOUNT', os.path.join(tmp, 'desks')), \
                mock.patch.object(tchost, 'CMDLINE', os.path.join(tmp, 'cmdline')), \
                mock.patch.object(host_cli.os.path, 'ismount', lambda path: path == os.path.join(tmp, 'desks')):
            self.assertEqual(host_cli.cmd_keep_settings(), 0)
        return said

    def test_one_line_per_change_also_on_a_pc_that_runs_one_desk(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'desks'))
            one_desk = dict(copy.deepcopy(tcsettings.DEFAULTS['host']), desks_max=1)   # this PC runs one desk: no host service
            write(os.path.join(tmp, 'host.json'), json.dumps(one_desk))
            self.assertEqual(self.keep(tmp, 'boot=live tc_slot=A'), [self.LINE])
            kept = os.path.join(tmp, 'desks', host_cli.SETTINGS_KEPT)
            self.assertEqual(tchost.read_json(kept)['desks_max'], 1)
            self.assertEqual(self.keep(tmp, 'boot=live tc_slot=A'), [], 'nothing new: no line')
            write(os.path.join(tmp, 'host.json'), json.dumps(dict(one_desk, desks_max=2)))
            self.assertEqual(self.keep(tmp, 'boot=live tc_slot=A'), [self.LINE])
            self.assertEqual(tchost.read_json(kept)['desks_max'], 2)
            write(os.path.join(tmp, 'host.json'), json.dumps(dict(one_desk, desks_max=3)))
            self.assertEqual(self.keep(tmp, 'boot=live tc_slot=A tc_desk=2'), [], 'never in a desk VM')
            self.assertEqual(tchost.read_json(kept)['desks_max'], 2)

    def test_the_settings_service_passes_the_line_on(self):
        import contextlib
        import io
        settings = load('thinclient_settings_for_host', RFS / 'usr/local/sbin/thinclient-settings')
        self.assertEqual(settings.RESTART['host'], [['/usr/local/sbin/thinclient-host', 'keep-settings']])
        self.assertIn(settings.RESTART['host'][0][0], settings.SAYS)
        says = [sys.executable, '-c', f'print({self.LINE!r}); import sys; print("not this", file=sys.stderr)']
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            settings.run_command(says)
        self.assertEqual(out.getvalue(), '', 'other commands stay silent, as before')
        with mock.patch.object(settings, 'SAYS', (sys.executable,)), contextlib.redirect_stdout(out):
            settings.run_command(says)
            settings.run_command([os.path.join(os.path.dirname(sys.executable), 'no-such-command')])
        self.assertEqual(out.getvalue(), self.LINE + '\n', 'the same words, once, with nothing put in front')
        unit_text = (UNITS / 'thinclient-settings.service').read_text(encoding='utf-8')
        self.assertIn('ExecStartPost=-/usr/local/sbin/thinclient-host keep-settings', unit_text)


if __name__ == '__main__':
    unittest.main()


# ---------- P198: Switch off in the person's menu, on a PC with several desks (25 December 2026) ----------

class SwitchOffChannel(unittest.TestCase):
    """A desk says whether someone is signed in there and asks its host about Switch off; nothing else is taken."""

    def test_the_two_new_messages_and_nothing_looser(self):
        self.assertEqual(tchost.parse_agent_line('{"signed_in": true}', 2), ('signed_in', True))
        self.assertEqual(tchost.parse_agent_line('{"signed_in": false}', 1), ('signed_in', False))
        self.assertEqual(tchost.parse_agent_line('{"switch-off": "ask"}', 1), ('switch-off', 'ask'))
        self.assertEqual(tchost.parse_agent_line('{"switch-off": "go"}', 1), ('switch-off', 'go'))
        for bad in ('{"signed_in": 1}', '{"signed_in": "yes"}', '{"switch-off": "now"}', '{"switch-off": true}',
                    '{"switch-off": "ask", "desk": 2}', '{"poweroff": true}'):
            self.assertIsNone(tchost.parse_agent_line(bad, 1), bad)

    def test_the_hosts_answer_for_two_desks(self):
        run = {1: 'run', 2: 'run'}
        self.assertEqual(tchost.switch_off_answer(1, run, {1: True, 2: False}), 'ok')
        self.assertEqual(tchost.switch_off_answer(1, run, {1: True, 2: True}), 'other-desk-signed-in')
        self.assertEqual(tchost.switch_off_answer(1, run, {1: True}), 'failed', 'desk 2 has not said yet')
        self.assertEqual(tchost.switch_off_answer(1, {1: 'run', 2: 'asleep'}, {1: True, 2: True}), 'ok',
                         'an asleep desk has nobody signed in')
        self.assertEqual(tchost.switch_off_answer(1, {1: 'run', 2: 'paused'}, {1: True, 2: True}),
                         'other-desk-signed-in', 'a paused desk (monitor unplugged) keeps its session')
        self.assertEqual(tchost.switch_off_answer(1, run, {1: True, 2: False}, 'busy'), 'busy')
        self.assertEqual(tchost.switch_off_answer(1, run, {1: True, 2: False}, 'kept-on'), 'kept-on')
        self.assertEqual(tchost.switch_off_answer(1, run, {1: True, 2: True}, 'busy'), 'other-desk-signed-in')
        self.assertEqual(tchost.SWITCH_OFF_ANSWERS, host_cli.tcpower.HOST_ANSWERS)


class SwitchOffHost(unittest.TestCase):
    def setUp(self):
        host = object.__new__(host_cli.Host)
        host.want, host.signed_in, host.switching_off = {1: 'run', 2: 'run'}, {}, None
        host.told, self.runs = [], []
        host.tell = lambda desk, kind, value: host.told.append((desk, kind, value))
        self.host, self.busy = host, None
        patches = [mock.patch.object(host_cli, 'run', lambda cmd, **k: self.runs.append(cmd)),
                   mock.patch.object(host_cli, 'log', lambda text: None),
                   mock.patch.object(host_cli.tcpower, 'busy_reason', lambda units_active: self.busy)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def poweroffs(self):
        return self.runs.count(['systemctl', 'poweroff'])

    def test_desk_1_switches_off_and_the_pc_follows_once_desk_1_has_stopped(self):
        h = self.host
        h.message(1, '{"signed_in": true}')
        h.message(2, '{"signed_in": false}')
        h.message(1, '{"switch-off": "ask"}')
        self.assertEqual(h.told, [(1, 'switch-off', 'ok')])
        h.message(1, '{"switch-off": "go"}')
        self.assertFalse(h.switch_off_round(), 'desk 1 is still running')
        h.want[1] = 'asleep'            # it shut down by itself after "go"
        self.assertTrue(h.switch_off_round())
        self.assertEqual(self.poweroffs(), 1)

    def test_someone_signed_in_on_desk_2_refuses(self):
        h = self.host
        h.message(1, '{"signed_in": true}')
        h.message(2, '{"signed_in": true}')
        h.message(1, '{"switch-off": "ask"}')
        self.assertEqual(h.told, [(1, 'switch-off', 'other-desk-signed-in')])
        self.assertIsNone(h.switching_off)

    def test_signed_in_on_desk_2_meanwhile_only_desk_1_sleeps(self):
        h = self.host
        h.message(2, '{"signed_in": false}')
        h.message(1, '{"switch-off": "ask"}')
        h.message(1, '{"switch-off": "go"}')
        h.message(2, '{"signed_in": true}')
        h.want[1] = 'asleep'
        self.assertFalse(h.switch_off_round())
        self.assertEqual(self.poweroffs(), 0)
        self.assertIsNone(h.switching_off)

    def test_an_update_being_written_refuses_and_holds(self):
        h = self.host
        h.message(2, '{"signed_in": false}')
        self.busy = 'busy'
        h.message(1, '{"switch-off": "ask"}')
        self.assertEqual(h.told, [(1, 'switch-off', 'busy')])
        self.busy = None
        h.message(1, '{"switch-off": "ask"}')
        h.message(1, '{"switch-off": "go"}')
        self.busy = 'busy'               # began between the ask and the stop
        h.want[1] = 'asleep'
        self.assertFalse(h.switch_off_round())
        self.assertEqual(self.poweroffs(), 0)

    def test_only_the_desk_that_asked_can_say_go(self):
        h = self.host
        h.message(2, '{"signed_in": false}')
        h.message(1, '{"signed_in": false}')
        h.message(2, '{"switch-off": "go"}')        # never asked
        self.assertIsNone(h.switching_off)
        h.message(1, '{"switch-off": "ask"}')
        h.message(2, '{"switch-off": "go"}')        # desk 2 cannot finish desk 1's ask
        self.assertFalse(h.switching_off['go'])
        h.want[2] = 'asleep'
        self.assertFalse(h.switch_off_round())
        self.assertEqual(self.poweroffs(), 0)

    def test_a_desk_that_has_not_said_yet_makes_it_failed(self):
        self.host.message(1, '{"switch-off": "ask"}')
        self.assertEqual(self.host.told, [(1, 'switch-off', 'failed')])

    def test_an_ask_without_go_lapses(self):
        h = self.host
        h.message(2, '{"signed_in": false}')
        h.message(1, '{"switch-off": "ask"}')
        h.switching_off['until'] = 0
        self.assertFalse(h.switch_off_round())
        self.assertIsNone(h.switching_off)
        h.want[1] = 'asleep'
        self.assertFalse(h.switch_off_round())
        self.assertEqual(self.poweroffs(), 0)

    def test_power_round_runs_it_first_and_a_new_start_forgets_what_a_desk_said(self):
        source = (RFS / 'usr/local/sbin/thinclient-host').read_text(encoding='utf-8')
        self.assertIn('    def power_round(self):\n        if self.switch_off_round():\n            return', source)
        self.assertIn("self.signed_in.pop(desk, None)      # P198", source)


class SwitchOffDesk(unittest.TestCase):
    """The desk's side: what it tells the host about its sign-in, and thinclient-profile-ctl's asks carried over."""

    def test_signed_in_is_told_at_once_on_a_change_and_again_every_resend(self):
        now, value = [100.0], [False]
        p = desk_cli.Presence(look=lambda: value[0], clock=lambda: now[0])
        msg = p.due()
        self.assertEqual(msg, b'{"signed_in":false}\n')
        p.was_sent(msg)
        now[0] += desk_cli.PRESENCE_EVERY
        self.assertIsNone(p.due(), 'unchanged: not again before RESEND')
        value[0] = True
        now[0] += desk_cli.PRESENCE_EVERY
        msg = p.due()
        self.assertEqual(msg, b'{"signed_in":true}\n')
        p.was_sent(msg)
        value[0] = False                 # signed out again within RESEND: still told at once
        now[0] += desk_cli.PRESENCE_EVERY
        self.assertEqual(p.due(), b'{"signed_in":false}\n')
        p.was_sent(b'{"signed_in":false}\n')
        now[0] += desk_cli.RESEND
        self.assertEqual(p.due(), b'{"signed_in":false}\n', 'again every RESEND (the host may have restarted)')
        value[0] = None
        now[0] += desk_cli.RESEND
        self.assertIsNone(p.due(), 'not known: nothing is said')

    def test_signed_in_now_reads_presence(self):
        self.assertTrue(desk_cli.signed_in_now(lambda: {'signed_in': True, 'idle_seconds': 0}))
        self.assertIsNone(desk_cli.signed_in_now(lambda: {'available': True}))

        def down():
            raise desk_cli.tcweb.CtlError('unavailable', 'down', 503)
        self.assertIsNone(desk_cli.signed_in_now(down))

    def pair(self):
        import socket
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        return a, b

    def answer(self, sock):
        sock.settimeout(2)
        return json.loads(sock.recv(256).split(b'\n', 1)[0])

    def test_an_ask_waits_for_the_hosts_answer(self):
        now = [0.0]
        asks = desk_cli.PowerAsks(clock=lambda: now[0])
        ctl, conn = self.pair()
        ctl.sendall(b'{"switch-off": "ask"}\n')
        written = []
        asks.take(conn, lambda msg: written.append(msg) or True)
        self.assertEqual(written, [b'{"switch-off":"ask"}\n'])
        self.assertEqual(len(asks.waiting), 1)
        asks.from_host(desk_cli.host_switch_off('{"switch-off": "other-desk-signed-in"}'))
        self.assertEqual(self.answer(ctl), {'switch-off': 'other-desk-signed-in'})

    def test_no_answer_in_time_or_no_channel_is_failed(self):
        now = [0.0]
        asks = desk_cli.PowerAsks(clock=lambda: now[0])
        ctl, conn = self.pair()
        ctl.sendall(b'{"switch-off": "ask"}\n')
        asks.take(conn, lambda msg: True)
        now[0] += desk_cli.HOST_ANSWER_SECONDS
        asks.expire()
        self.assertEqual(self.answer(ctl), {'switch-off': 'failed'})
        ctl2, conn2 = self.pair()
        ctl2.sendall(b'{"switch-off": "ask"}\n')
        asks.take(conn2, lambda msg: False)         # the channel is not open
        self.assertEqual(self.answer(ctl2), {'switch-off': 'failed'})

    def test_a_late_answer_from_the_host_reaches_nobody(self):
        now = [0.0]
        asks = desk_cli.PowerAsks(clock=lambda: now[0])
        ctl, conn = self.pair()
        ctl.sendall(b'{"switch-off": "ask"}\n')
        asks.take(conn, lambda msg: True)
        now[0] += desk_cli.HOST_ANSWER_SECONDS
        asks.expire()
        self.assertEqual(self.answer(ctl), {'switch-off': 'failed'})
        asks.from_host('ok')                         # the host's yes, too late: nobody waits for it
        self.assertEqual(asks.waiting, [])

    def test_go_is_written_at_once_and_anything_else_refused(self):
        asks = desk_cli.PowerAsks()
        ctl, conn = self.pair()
        ctl.sendall(b'{"switch-off": "go"}\n')
        written = []
        asks.take(conn, lambda msg: written.append(msg) or True)
        self.assertEqual((written, self.answer(ctl)), ([b'{"switch-off":"go"}\n'], {'switch-off': 'sent'}))
        ctl2, conn2 = self.pair()
        ctl2.sendall(b'{"poweroff": true}\n')
        asks.take(conn2, lambda msg: self.fail('nothing goes to the host'))
        self.assertEqual(self.answer(ctl2), {'switch-off': 'failed'})
        self.assertIsNone(desk_cli.host_switch_off('{"switch-off": "maybe"}'))
        self.assertIsNone(desk_cli.host_switch_off('{"bluetooth": "granted"}'))

    def test_the_socket_is_root_only(self):
        source = (RFS / 'usr/local/sbin/thinclient-desk').read_text(encoding='utf-8')
        self.assertIn('    sock.bind(path)\n    os.chmod(path, 0o600)', source)
