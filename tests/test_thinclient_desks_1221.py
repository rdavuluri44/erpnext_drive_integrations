"""Desks, next thin-client update (owner, 21 December 2026): desks start faster (no live-media-timeout: live-boot waited
30 s before it looked for the desk's system), desk 2 from 16 GB (an 8 GB PC is a host with desk 1 alone), the memory
split counts what the PC already holds, compressed memory and an encrypted swap file on TC_DESKS, the PC's own touchpad
to the desk with its own keyboard, and desk 2 started by plugging in a monitor later on whichever free port (host
with one monitor at the start). The image's own files are imported for real; the PC's sysfs, systemctl, QEMU and the
swap tools are faked. Written with AI assistance (Claude Code)."""
import copy
import importlib.machinery
import importlib.util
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
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tchost  # noqa: E402
import tcsettings  # noqa: E402

GOOD = dict(line='boot=live quiet tc_slot=A tc_esp=abc', own_disk='/dev/sda', internal=True, desktop=False, kvm=True,
            qemu=True, mem_mb=7800, floor_mb=8 * 1024 * 90 // 100, monitors=3, desks_part='/dev/sda7',
            free_bytes=None, cores=4, connected=1)
HOST_SOURCE = (RFS / 'usr/local/sbin/thinclient-host').read_text(encoding='utf-8')


def cfg(**kw):
    return dict(copy.deepcopy(tcsettings.DEFAULTS['host']), **kw)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text)


class FasterStart(unittest.TestCase):
    def test_no_live_media_timeout_on_a_desk(self):
        # live-boot's find_livefs returns at once while its try count is under live-media-timeout: 30 waited 30 s
        words = tchost.desk_cmdline('boot=live live-media-timeout=30 console=tty1', 1, False).split()
        self.assertNotIn('live-media-timeout=30', words)
        self.assertFalse([w for w in words if w.startswith('live-media-timeout')], 'nor taken from the host')
        self.assertIn('live-media=/dev/vda', words)


class Settings(unittest.TestCase):
    def test_defaults_and_ranges(self):
        h = tcsettings.DEFAULTS['host']
        self.assertEqual((h['second_desk_memory_gb'], h['zram_percent'], h['swap_gb'], h['min_monitors']),
                         (16, 50, 32, 1))
        self.assertEqual(tcsettings.LIMITS['host.second_desk_memory_gb'], (8, 64))
        self.assertEqual(tcsettings.LIMITS['host.zram_percent'], (0, 100))
        self.assertEqual(tcsettings.LIMITS['host.swap_gb'], (0, 64))
        self.assertEqual(tcsettings.host_errors(cfg()), [])
        for name, bad in (('second_desk_memory_gb', 7), ('second_desk_memory_gb', 65), ('zram_percent', 101),
                          ('zram_percent', -1), ('swap_gb', 65), ('swap_gb', True), ('min_monitors', 0)):
            self.assertTrue(tcsettings.host_errors(cfg(**{name: bad})), (name, bad))
        self.assertTrue(tcsettings.host_errors(cfg(min_memory_gb=16, second_desk_memory_gb=12)),
                        'desk 2 never needs less than the host itself')
        self.assertEqual(tcsettings.host_errors(cfg(zram_percent=0, swap_gb=0)), [], '0: none')


class Memory(unittest.TestCase):
    def test_eight_gb_is_a_host_with_desk_one_alone(self):
        mode, reason, _ = tchost.decide(cfg(), GOOD)
        self.assertEqual(mode, tchost.HOST)
        self.assertIn('desk 1 only', reason)
        self.assertEqual(tchost.desk_count(cfg(), 3, 7800, tchost.second_desk_floor_mb(cfg())), 1)
        self.assertEqual(tchost.desk_count(cfg(), 3, 15200, tchost.second_desk_floor_mb(cfg())), 2,
                         'a PC sold as 16 GB shows a little less')
        self.assertEqual(tchost.decide(cfg(), dict(GOOD, mem_mb=15200))[1], '2 desks: every condition holds')
        self.assertEqual(tchost.decide(cfg(), dict(GOOD, mem_mb=4000))[0], tchost.NATIVE, 'under 8 GB: no host')
        self.assertEqual(tchost.decide(cfg(desks_max=1), dict(GOOD, mem_mb=15200))[0], tchost.NATIVE,
                         'one desk by the admin\'s setting stays as before')

    def test_test_images_lower_the_second_floor_too(self):
        self.assertEqual(tchost.second_desk_floor_mb(cfg()), 16 * 1024 * 90 // 100)
        self.assertEqual(tchost.second_desk_floor_mb(cfg(), 'tc_host_test_mb=3000', test=True), 3000)
        self.assertEqual(tchost.second_desk_floor_mb(cfg(), 'tc_host_test_mb=3000', test=False), 16 * 1024 * 90 // 100)

    def test_the_split_counts_what_the_pc_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'meminfo')
            write(path, 'MemTotal:        7854080 kB\nShmem:           1740800 kB\n')
            self.assertEqual(tchost.shared_mb(path), 1700)
            self.assertEqual(tchost.shared_mb(os.path.join(tmp, 'none')), 0)
        # the 8 GB laptop of 21 December 2026: two desks of 2873 MiB each before; now desk 1 alone, less what is held
        self.assertEqual(tchost.desk_memory(cfg(), 7670, 2, 900), 2873)
        self.assertEqual(tchost.desk_memory(cfg(), 7670, 1, 900 + 700), 4096)
        self.assertEqual(tchost.desk_memory(cfg(), 7670, 2, 900 + 1700), 2023)
        self.assertIn("desk_memory_mb=tchost.desk_memory(cfg, f['mem_mb'], desks, f['shared_mb'])", HOST_SOURCE)


class Swap(unittest.TestCase):
    def test_desks_room_holds_the_swap_when_the_disk_has_it(self):
        self.assertEqual(tchost.desks_part_mb(cfg(), 40 * tchost.GIB), 1024 + 32 * 1024)
        self.assertEqual(tchost.desks_part_mb(cfg(), 20 * tchost.GIB), 1024, 'no room: the desks\' disks alone')
        self.assertEqual(tchost.desks_part_mb(cfg(swap_gb=0), 40 * tchost.GIB), 1024)
        line = tchost.desks_partition_command('/dev/sda', 2048, 512, 33 * 1024)
        self.assertIn(f'--new=0:2048:{2048 + 33 * 1024 * tchost.MIB // 512 - 1}', line)
        self.assertIn('make_desks_partition(f, cfg)', HOST_SOURCE)

    def test_swap_size_keeps_the_desks_room(self):
        self.assertEqual(tchost.swap_mb(cfg(), 33 * tchost.GIB), 32 * 1024)
        self.assertEqual(tchost.swap_mb(cfg(), 900 * tchost.MIB), 0, 'an old 1 GB TC_DESKS: no swap')
        self.assertEqual(tchost.swap_mb(cfg(), 10 * tchost.GIB), 9 * 1024, 'less when there is less room')
        self.assertEqual(tchost.swap_mb(cfg(), 1 * tchost.GIB, have_mb=32 * 1024), 32 * 1024, 'the file counts')
        self.assertEqual(tchost.swap_mb(cfg(swap_gb=0), 40 * tchost.GIB), 0)
        self.assertEqual(tchost.zram_mb(cfg(), 7670), 3835)
        self.assertEqual(tchost.zram_mb(cfg(zram_percent=0), 7670), 0)

    def test_a_new_random_key_at_every_start(self):
        commands = tchost.swap_commands('/dev/loop3')
        opened = commands[0]
        self.assertEqual(opened[:4], ['cryptsetup', 'open', '--type', 'plain'])
        self.assertIn('/dev/urandom', opened)
        self.assertEqual(opened[-2:], ['/dev/loop3', tchost.SWAP_NAME])
        self.assertEqual(commands[-1], ['swapon', '-p', str(tchost.SWAP_PRIORITY), f'/dev/mapper/{tchost.SWAP_NAME}'])
        self.assertGreater(tchost.ZRAM_PRIORITY, tchost.SWAP_PRIORITY, 'compressed memory first')
        self.assertEqual(tchost.swap_file_command('/x/swap.img', 1024), ['fallocate', '-l', '1024M', '/x/swap.img'])
        self.assertEqual(tchost.swaps_active('Filename Type Size Used Priority\n/dev/zram0 partition 1 0 100\n'
                                             '/dev/dm-0 partition 2 0 10\n'), ['/dev/zram0', '/dev/dm-0'])

    def test_the_host_sets_it_up_once_per_start(self):
        host = load_host()
        calls = []

        def fake_run(cmd, check=False, quiet=False, data=None):
            calls.append(cmd)
            out = {'zramctl': '/dev/zram0\n', 'losetup': '/dev/loop7\n'}.get(cmd[0], '')
            return mock.Mock(returncode=0, stdout=out, stderr='')

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(host, 'run', fake_run), \
                mock.patch.object(host, 'swaps', return_value=[]), mock.patch.object(host.tchost, 'DESKS_MOUNT', tmp), \
                mock.patch.object(host.os, 'statvfs', create=True,
                                  return_value=mock.Mock(f_bavail=40 * 1024 * 256, f_frsize=4096)):
            host.memory_room(cfg(), 7670)
        names = [c[0] for c in calls]
        self.assertEqual(names, ['modprobe', 'zramctl', 'mkswap', 'swapon', 'fallocate', 'losetup', 'cryptsetup',
                                 'mkswap', 'swapon'])
        self.assertIn('3835M', calls[1])
        self.assertIn('/dev/loop7', calls[6])
        calls.clear()
        with mock.patch.object(host, 'run', fake_run), \
                mock.patch.object(host, 'swaps', return_value=['/dev/zram0', '/dev/mapper/tcswap']):
            host.memory_room(cfg(), 7670)
        self.assertEqual(calls, [], 'already on: nothing again when the service restarts')
        self.assertIn("memory_room(self.cfg, self.info.get('mem_mb', 0))", HOST_SOURCE)


class Touchpad(unittest.TestCase):
    def make(self, root, name, abs_bits, key_bits, props, place='platform/i2c-ELAN0001:00'):
        base = os.path.join(root, name, 'device')
        write(os.path.join(base, 'capabilities', 'abs'), abs_bits)
        write(os.path.join(base, 'capabilities', 'key'), key_bits)
        write(os.path.join(base, 'capabilities', 'ev'), 'b')
        write(os.path.join(base, 'properties'), props)
        return base, place

    def test_the_pcs_own_touchpad_is_found(self):
        mt = format(1 << tchost.ABS_MT_POSITION_X | 3, 'x')
        finger = format(1 << tchost.BTN_TOOL_FINGER | 1 << tchost.BTN_LEFT, 'x')
        with tempfile.TemporaryDirectory() as tmp:
            places = dict([self.make(tmp, 'event4', mt, finger, '5'),                       # the laptop's touchpad
                           self.make(tmp, 'event5', mt, finger, '2'),                       # a touch screen
                           self.make(tmp, 'event6', mt, finger, '1', 'pci0000:00/usb1/1-2/1-2:1.0'),   # a USB pad
                           self.make(tmp, 'event3', '3', finger, '1')])                     # its mouse node
            real = {os.path.join(tmp, n, 'device'): '/sys/devices/' + places[os.path.join(tmp, n, 'device')]
                    for n in ('event3', 'event4', 'event5', 'event6')}
            with mock.patch.object(tchost.os.path, 'realpath', side_effect=lambda p: real.get(p, p)):
                self.assertEqual(tchost.builtin_touchpads(tmp), ['event4'])

    def test_it_goes_to_the_desk_with_the_pcs_own_keyboard(self):
        devices = [{'event': 'event2', 'kind': 'keyboard', 'usb': '', 'name': 'AT Translated Set 2 keyboard'},
                   {'event': 'event9', 'kind': 'keyboard', 'usb': '1-2', 'name': 'USB keyboard'}]
        self.assertEqual(tchost.touchpad_desk({}, devices), 1)
        self.assertEqual(tchost.touchpad_desk({tchost.device_key(devices[0]): 1, tchost.device_key(devices[1]): 2},
                                              devices), 1)
        self.assertEqual(tchost.touchpad_desk({tchost.device_key(devices[0]): 2}, devices), 2)
        cmd = tchost.qemu_command(1, mem_mb=2048, cpus=2, slot_device='/dev/sda3', kernel='k', initrd='i', line='l',
                                  disk='d', ids=tchost.desk_ids(b'x' * 32, 1), gl=False, agent='a', qmp='q',
                                  audio=False, touchpads=['event4'])
        self.assertIn('virtio-input-host-pci,evdev=/dev/input/event4', cmd)
        cmd = tchost.qemu_command(2, mem_mb=2048, cpus=2, slot_device='/dev/sda3', kernel='k', initrd='i', line='l',
                                  disk='d', ids=tchost.desk_ids(b'x' * 32, 2), gl=False, agent='a', qmp='q',
                                  audio=False)
        self.assertFalse([w for w in cmd if 'virtio-input-host' in w])
        self.assertIn('tchost.touchpad_desk(seats, tchost.input_devices()) == desk', HOST_SOURCE)


class PluggedLater(unittest.TestCase):
    found = [{'name': 'eDP-1', 'connected': True}, {'name': 'HDMI-A-1', 'connected': False},
             {'name': 'DP-1', 'connected': False}]

    def test_the_connected_monitor_is_desk_ones(self):
        found = [{'name': 'DP-1', 'connected': False}, {'name': 'DP-2', 'connected': True},
                 {'name': 'HDMI-A-1', 'connected': False}]
        self.assertEqual(tchost.desk_outputs(found, 2), {1: 'DP-2', 2: 'DP-1'})
        self.assertEqual(tchost.desk_outputs(found, 2, [{'desk': 1, 'output': 'HDMI-A-1'}]),
                         {1: 'HDMI-A-1', 2: 'DP-2'}, 'a pin still wins')

    def test_desk_two_takes_the_port_its_monitor_is_plugged_into(self):
        by_desk = tchost.desk_outputs(self.found, 2)
        self.assertEqual(by_desk, {1: 'eDP-1', 2: 'HDMI-A-1'})
        self.assertIsNone(tchost.follow_monitors(by_desk, ['eDP-1'], (), {1}), 'nothing plugged in')
        self.assertIsNone(tchost.follow_monitors(by_desk, ['eDP-1', 'HDMI-A-1'], (), {1}), 'its own port')
        self.assertEqual(tchost.follow_monitors(by_desk, ['eDP-1', 'DP-1'], (), {1}), {1: 'eDP-1', 2: 'DP-1'})
        self.assertIsNone(tchost.follow_monitors(by_desk, ['eDP-1', 'DP-1'], (), {1, 2}), 'a running desk stays')
        self.assertIsNone(tchost.follow_monitors(by_desk, ['eDP-1', 'DP-1'], [{'desk': 2, 'output': 'HDMI-A-1'}],
                                                 {1}), 'a pinned desk stays')
        self.assertIsNone(tchost.follow_monitors({1: 'eDP-1'}, ['eDP-1', 'DP-1'], (), {1}), 'desk 1 alone')
        self.assertIn('self.follow_monitors(connected)', HOST_SOURCE)
        self.assertIn("swaymsg('reload')", HOST_SOURCE)


class SecondMonitorUnderSixteen(unittest.TestCase):
    """Owner, 22 December 2026 (Table 3 of the next thin-client update, option B): a second monitor on a PC that cannot
    offer one more desk shows a short text, never a mirrored picture."""

    def test_the_agreed_texts(self):
        self.assertEqual(tchost.spare_text(tchost.SPARE_MEMORY, 16),
                         'A second desk needs 16 GB of memory in this PC. Ask IT.')
        self.assertEqual(tchost.spare_text(tchost.SPARE_FULL), 'This PC already runs all the desks it can.')
        self.assertEqual(tchost.TEXT_ONE_DESK, 'This PC can run one desk only.')
        self.assertEqual(tcsettings.DEFAULTS['host']['second_desk_memory_gb'], 16, 'the agreed text names the default')
        self.assertFalse(hasattr(tchost, 'TEXT_PENDING_OWNER'))

    def test_a_host_held_by_its_memory_covers_every_port_no_desk_has(self):
        text = tchost.sway_config({1: 'eDP-1'}, {'HDMI-A-1': (1280, 1024)}, spare=['HDMI-A-1', 'DP-1'],
                                  spare_kind=tchost.SPARE_MEMORY, second_gb=16)
        self.assertIn('  id spare', text)
        self.assertIn('  output HDMI-A-1\n  output DP-1', text)
        self.assertIn('thinclient-host spare 1280 memory 16', text)
        self.assertEqual(tchost.bar_text(tchost.spare_line(1280, tchost.SPARE_MEMORY, 16)),
                         'A second desk needs 16 GB of memory in this PC. Ask IT.')
        self.assertIn("memory_held=desks < tchost.desk_count(cfg, f['monitors'])", HOST_SOURCE)

    def test_a_host_with_its_most_desks_says_so(self):
        text = tchost.sway_config({1: 'eDP-1', 2: 'HDMI-A-1'}, {}, spare=['DP-1'], spare_kind=tchost.SPARE_FULL)
        self.assertIn('thinclient-host spare 1920 full 16', text)
        self.assertEqual(tchost.bar_text(tchost.spare_line(1920, tchost.SPARE_FULL)),
                         'This PC already runs all the desks it can.')
        self.assertNotIn('id spare', tchost.sway_config({1: 'eDP-1'}, {}), 'no port without a desk: no bar')
        self.assertIn("spare = [o['name'] for o in found if o['name'] not in by_desk.values()]\n", HOST_SOURCE)
        self.assertIn('kind = tchost.SPARE_MEMORY if memory_held else tchost.SPARE_FULL', HOST_SOURCE)


class OneDeskSecondMonitor(unittest.TestCase):
    """Table 3, the PC that runs one desk directly: every monitor but the Desk's shows "This PC can run one desk
    only." through the kiosk's "onedesk" bar, which sway can only add outputs to at run time."""

    @staticmethod
    def out(name, width=1920, height=1080, active=True):
        return {'name': name, 'active': active, 'current_mode': {'width': width, 'height': height}}

    def test_only_on_a_pc_that_runs_one_desk_directly(self):
        self.assertTrue(tchost.onedesk_wanted({'mode': tchost.NATIVE}, 'boot=live tc_slot=A'))
        self.assertTrue(tchost.onedesk_wanted({}, 'boot=live'), 'mode not known: as native')
        self.assertFalse(tchost.onedesk_wanted({'mode': tchost.HOST}, 'boot=live'), 'a host has its own texts')
        self.assertFalse(tchost.onedesk_wanted({'mode': tchost.NATIVE}, 'boot=live tc_desk=2'), 'a desk VM')
        self.assertFalse(tchost.onedesk_wanted({'mode': tchost.NATIVE}, 'boot=live tc_mode=install'), 'an install start')
        # Next to Windows (the desktop option): one desk, and nothing on the other monitors (screens table, 24 December
        # 2026); the stick start keeps the text.
        self.assertFalse(tchost.onedesk_wanted({'mode': tchost.NATIVE}, 'boot=live tc_route=desktop'), 'next to Windows')
        self.assertTrue(tchost.onedesk_wanted({'mode': tchost.NATIVE}, 'boot=live tc_route=stick'), 'a stick start')

    def test_one_monitor_shows_nothing(self):
        commands, added, shown, _ = tchost.onedesk_plan([self.out('eDP-1')], [{'name': 'desk', 'output': 'eDP-1'}])
        self.assertEqual((commands, added, shown), ([], [], False))

    def test_a_second_monitor_gets_the_bar_once_at_its_own_height(self):
        outs = [self.out('eDP-1'), self.out('HDMI-A-1', 1280, 1024), self.out('DP-1', active=False)]
        spaces = [{'name': 'desk', 'output': 'eDP-1'}, {'name': '1', 'output': 'HDMI-A-1'}]
        commands, added, shown, width = tchost.onedesk_plan(outs, spaces)
        self.assertEqual(commands, ['bar onedesk height 1024', 'bar onedesk output HDMI-A-1'])
        self.assertEqual((added, shown, width), (['HDMI-A-1'], True, 1280))
        again = tchost.onedesk_plan(outs, spaces, added)
        self.assertEqual(again[:3], ([], ['HDMI-A-1'], True), 'added once')
        self.assertEqual(tchost.bar_text(tchost.onedesk_line(1280)), 'This PC can run one desk only.')

    def test_never_over_the_desk(self):
        # the Desk's monitor was unplugged: the Desk moved to the monitor that had the text; sway cannot take a monitor
        # off a bar, so the bar is hidden everywhere
        outs = [self.out('HDMI-A-1')]
        _, added, shown, _ = tchost.onedesk_plan(outs, [{'name': 'desk', 'output': 'HDMI-A-1'}], ['HDMI-A-1'])
        self.assertFalse(shown)
        _, _, shown, _ = tchost.onedesk_plan(outs + [self.out('eDP-1')], [{'name': 'desk', 'output': 'HDMI-A-1'}],
                                             ['HDMI-A-1'])
        self.assertFalse(shown, 'the Desk is on an output of the bar: hidden')

    def test_the_kiosk_starts_the_watcher_and_its_bar_on_no_monitor(self):
        config = (RFS / 'usr/share/thinclient/sway/config').read_text(encoding='utf-8')
        bar = config[config.index('  id onedesk'):]
        bar = bar[:bar.index('\n}')]
        self.assertIn('output thinclient-no-output', bar)
        self.assertIn('mode invisible', bar)
        self.assertIn('status_command /usr/local/sbin/thinclient-host onedesk', bar)
        self.assertIn('exec /usr/local/sbin/thinclient-host onedesk-watch', config)
        self.assertIn("if cmd == 'onedesk-watch':", HOST_SOURCE)


class Report(unittest.TestCase):
    def test_swap_and_touchpad_in_the_support_report(self):
        text = tchost.report(tchost.HOST, 'desk 1 only', dict(GOOD, second_floor_mb=14745), cfg(), 1, {1: 'running'},
                             {}, {1: 'eDP-1'}, 4096, '', '/dev/zram0, /dev/dm-0', ['event4'])
        self.assertIn('desk 2 needs 14745 MiB', text)
        self.assertIn('swap (host.zram_percent 50, host.swap_gb 32): /dev/zram0, /dev/dm-0', text)
        self.assertIn("the PC's own touchpad: event4", text)


def load_host():
    name = 'thinclient_host_cli_1221'
    loader = importlib.machinery.SourceFileLoader(name, str(RFS / 'usr/local/sbin/thinclient-host'))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


if __name__ == '__main__':
    unittest.main()
