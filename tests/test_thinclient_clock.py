"""The PC's clock where Windows is present, and the time from the network at every start (owner, 21 December 2026:
"detect and correct time to local in next update"; approach agreed 22 December 2026): Windows found or not from the
partitions (GPT type, NTFS, BitLocker; removable and USB disks skipped), /etc/adjtime LOCAL or UTC, the hardware clock
read as local time and the clock set once, the wait for the internet time, our server's Date over HTTPS, the setting
(default, range, left out of the signed file at its default), the units and the image wiring. The image's own files
are imported for real; blkid, the hardware clock, the system clock and the network are faked. What needs a real PC is
in docs/guides/thin-clients.md, section 22. Written with AI assistance (Claude Code)."""
import datetime
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import zoneinfo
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
import tcclock  # noqa: E402
import tcsettings  # noqa: E402

DESK = 'https://desk.example.com/'
MSR = 'PART_ENTRY_SCHEME=gpt\nPART_ENTRY_TYPE=e3c9e316-0b5c-4db8-817d-f92df00215ae\n'
NTFS = 'TYPE=ntfs\nPART_ENTRY_TYPE=ebd0a0a2-b9e5-4433-87c0-68b6b72699c7\n'
EXT4 = 'TYPE=ext4\nPART_ENTRY_TYPE=0fc63daf-8483-4772-8e79-3d69d8477de4\n'
VFAT = 'TYPE=vfat\nPART_ENTRY_TYPE=c12a7328-f81f-11d2-ba4b-00a0c93ec93b\n'
try:
    KOLKATA = zoneinfo.ZoneInfo('Asia/Kolkata')
except zoneinfo.ZoneInfoNotFoundError:      # Windows without the tzdata package
    KOLKATA = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def make_disks(base, disks):
    """A fake /sys/block: {disk: {'removable': '0', 'usb': False, 'parts': [names]}}."""
    block = os.path.join(base, 'block')
    devices = os.path.join(base, 'devices')
    os.makedirs(block)
    for disk, spec in disks.items():
        real = os.path.join(devices, 'usb1' if spec.get('usb') else 'pci0', disk)
        os.makedirs(real)
        with open(os.path.join(real, 'removable'), 'w') as handle:
            handle.write(spec.get('removable', '0') + '\n')
        for part in spec.get('parts', []):
            os.makedirs(os.path.join(real, part))
            with open(os.path.join(real, part, 'partition'), 'w') as handle:
                handle.write('1\n')
        try:
            os.symlink(real, os.path.join(block, disk), target_is_directory=True)
        except OSError:     # Windows without symlink rights: a plain folder (USB disks then cannot be told)
            os.rename(real, os.path.join(block, disk))
    return block


class Detect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def probe_of(self, table):
        return lambda dev: table.get(dev, '')

    def test_a_pc_with_windows(self):
        block = make_disks(self.tmp.name, {'nvme0n1': {'parts': ['nvme0n1p1', 'nvme0n1p2', 'nvme0n1p3']}})
        probe = self.probe_of({'/dev/nvme0n1p1': VFAT, '/dev/nvme0n1p2': MSR, '/dev/nvme0n1p3': NTFS})
        self.assertEqual(tcclock.windows_present(block, probe), '/dev/nvme0n1p2')
        self.assertEqual(tcclock.mode_for('/dev/nvme0n1p2'), 'LOCAL')

    def test_ntfs_or_bitlocker_alone_counts(self):
        for text in (NTFS, 'TYPE=BitLocker\n', 'PART_ENTRY_TYPE=DE94BBA4-06D1-4D40-A16A-BFD50179D6AC\n'):
            self.assertTrue(tcclock.is_windows_part(tcclock.blkid_fields(text)), text)

    def test_a_thin_client_only_pc(self):
        block = make_disks(self.tmp.name, {'sda': {'parts': ['sda1', 'sda2', 'sda3']}})
        probe = self.probe_of({'/dev/sda1': VFAT, '/dev/sda2': EXT4, '/dev/sda3': EXT4})
        self.assertEqual(tcclock.windows_present(block, probe), '')
        self.assertEqual(tcclock.mode_for(''), 'UTC')

    def test_removable_usb_and_virtual_disks_are_not_the_pc(self):
        disks = {'sdb': {'removable': '1', 'parts': ['sdb1']}, 'loop0': {'parts': ['loop0p1']},
                 'zram0': {}, 'sr0': {}}
        if hasattr(os, 'symlink'):
            disks['sdc'] = {'usb': True, 'parts': ['sdc1']}
        block = make_disks(self.tmp.name, disks)
        probe = self.probe_of({'/dev/sdb1': NTFS, '/dev/loop0p1': NTFS, '/dev/sdc1': NTFS})
        found = tcclock.windows_present(block, probe)
        if os.path.islink(os.path.join(block, 'sdb')):
            self.assertEqual(found, '')
        else:
            self.assertNotIn(found, ('/dev/sdb1', '/dev/loop0p1'))

    def test_an_unreadable_partition_is_not_windows(self):
        block = make_disks(self.tmp.name, {'sda': {'parts': ['sda1']}})
        self.assertEqual(tcclock.windows_present(block, lambda dev: ''), '')
        self.assertEqual(tcclock.windows_present(os.path.join(self.tmp.name, 'none'), lambda dev: NTFS), '')


class Arithmetic(unittest.TestCase):
    def test_the_hardware_clock_read_as_local_time(self):
        # Windows wrote 22:50 (IST) into the hardware clock; the kernel reads it as 22:50 UTC.
        as_utc = int(datetime.datetime(2026, 12, 21, 22, 50, tzinfo=datetime.timezone.utc).timestamp())
        real = tcclock.rtc_as_local(as_utc, KOLKATA)
        self.assertEqual(as_utc - real, 5 * 3600 + 1800)
        self.assertEqual(datetime.datetime.fromtimestamp(real, datetime.timezone.utc).strftime('%H:%M'), '17:20')
        self.assertEqual(tcclock.rtc_as_local(as_utc, datetime.timezone.utc), as_utc)

    def test_adjtime_texts(self):
        self.assertEqual(tcclock.ADJTIME['LOCAL'].splitlines(), ['0.0 0 0.0', '0', 'LOCAL'])
        self.assertEqual(tcclock.ADJTIME['UTC'].splitlines()[-1], 'UTC')

    def test_http_date(self):
        self.assertEqual(tcclock.http_date('Mon, 21 Dec 2026 11:53:00 GMT'),
                         datetime.datetime(2026, 12, 21, 11, 53, tzinfo=datetime.timezone.utc).timestamp())
        for bad in (None, '', 'yesterday', 'Mon, 99 Foo 2026'):
            self.assertIsNone(tcclock.http_date(bad), bad)

    def test_server_time_and_the_step(self):
        self.assertEqual(tcclock.server_time(1000, 50.0, 51.0), 1001.0)
        self.assertEqual(tcclock.server_time(1000, 51.0, 50.0), 1000.5)
        self.assertFalse(tcclock.needs_step(2.5))
        self.assertTrue(tcclock.needs_step(-19800))

    def test_our_servers_https_only_in_order(self):
        self.assertEqual(tcclock.server_urls('https://settings.example.com/tc/settings.json', DESK + '\n',
                                             'http://updates.example.com/'),
                         ['https://settings.example.com/tc/settings.json', DESK])
        self.assertEqual(tcclock.server_urls('', '', ''), [])
        self.assertEqual(tcclock.server_urls(DESK, DESK, None), [DESK])


class FakeSystem:
    def __init__(self, now=1_800_000_000.0, synced=False, probe=None, answers=None, synced_after=None):
        self.clock = now
        self.is_synced = synced
        self.probe_table = probe or {}
        self.answers = list(answers or [])
        self.synced_after = synced_after
        self.set_to = []
        self.asked = []
        self.settled = 0

    def probe(self, dev):
        return self.probe_table.get(dev, '')

    def settle(self):
        self.settled += 1

    def now(self):
        return self.clock

    def set_clock(self, seconds):
        self.set_to.append(seconds)
        self.clock = seconds

    def sleep(self, seconds):
        self.clock += seconds
        if self.synced_after is not None and self.clock >= self.synced_after:
            self.is_synced = True

    def synced(self):
        return self.is_synced

    def ask(self, url):
        self.asked.append(url)
        answer = self.answers.pop(0) if self.answers else None
        if answer is None:
            return None
        return answer, self.clock, self.clock + 0.2


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = self.tmp.name
        self.paths = {
            'THINCLIENT_SYS_BLOCK': os.path.join(base, 'block'),
            'THINCLIENT_RTC_EPOCH': os.path.join(base, 'since_epoch'),
            'THINCLIENT_ADJTIME': os.path.join(base, 'etc/adjtime'),
            'THINCLIENT_LOCALTIME': os.path.join(base, 'etc/localtime'),
            'THINCLIENT_TIMEZONE_FILE': os.path.join(base, 'etc/timezone'),
            'THINCLIENT_TIMESYNC_SYNCED': os.path.join(base, 'synchronized'),
            'THINCLIENT_CLOCK_RUN': os.path.join(base, 'run/clock'),
            'THINCLIENT_CLOCK_FILE': os.path.join(base, 'etc/clock.json'),
            'THINCLIENT_SETTINGS_SOURCE': os.path.join(base, 'etc/settings-source.json'),
            'THINCLIENT_DESK_URL_FILE': os.path.join(base, 'etc/desk-url'),
            'THINCLIENT_UPDATE_CONF': os.path.join(base, 'etc/update.json'),
        }
        os.makedirs(os.path.join(base, 'etc'))
        saved = {k: os.environ.get(k) for k in self.paths}
        os.environ.update(self.paths)

        def restore():
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        self.addCleanup(restore)
        self.mod = load('thinclient_clock_test', RFS / 'usr/local/sbin/thinclient-clock')
        self.lines = []
        self.mod.log = self.lines.append
        make_disks(os.path.join(base, 'sys'), {'nvme0n1': {'parts': ['nvme0n1p1', 'nvme0n1p2']}})
        self.mod.SYS_BLOCK = os.path.join(base, 'sys', 'block')
        self.write('etc/timezone', 'Asia/Kolkata\n')
        tzfile = Path(zoneinfo.TZPATH[0] if zoneinfo.TZPATH else '/usr/share/zoneinfo') / 'Asia' / 'Kolkata'
        if tzfile.exists():
            self.write_bytes('etc/localtime', tzfile.read_bytes())
        else:
            try:
                import tzdata  # noqa: F401
                from importlib import resources
                blob = resources.files('tzdata.zoneinfo').joinpath('Asia', 'Kolkata').read_bytes()
                self.write_bytes('etc/localtime', blob)
            except ImportError:
                self.skip_zone = True

    def write(self, rel, text):
        path = os.path.join(self.tmp.name, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write(text)

    def write_bytes(self, rel, blob):
        path = os.path.join(self.tmp.name, rel)
        with open(path, 'wb') as handle:
            handle.write(blob)

    def read(self, key):
        with open(self.paths[key], encoding='utf-8') as handle:
            return handle.read()

    def need_zone(self):
        if getattr(self, 'skip_zone', False):
            self.skipTest('no time-zone data on this computer')

    def test_windows_present_local_time_set_once(self):
        self.need_zone()
        as_utc = int(datetime.datetime(2026, 12, 21, 22, 50, tzinfo=datetime.timezone.utc).timestamp())
        self.write('since_epoch', f'{as_utc}\n')
        system = FakeSystem(now=as_utc, probe={'/dev/nvme0n1p1': VFAT, '/dev/nvme0n1p2': MSR})
        self.assertEqual(self.mod.main(['x', 'rtc'], system), 0)
        self.assertEqual(self.read('THINCLIENT_ADJTIME').splitlines()[-1], 'LOCAL')
        self.assertEqual(system.set_to, [as_utc - 19800])
        self.assertEqual(system.settled, 1)
        self.assertIn('Windows found (/dev/nvme0n1p2)', self.lines[-1])
        self.assertIn('never written', self.lines[-1])
        self.assertIn('-19800 s', self.lines[-1])
        # A second run in the same start (the unit restarted) leaves the clock alone.
        self.assertEqual(self.mod.main(['x', 'rtc'], system), 0)
        self.assertEqual(len(system.set_to), 1)
        self.assertIn('already set', self.lines[-1])

    def test_windows_present_but_internet_time_already_in_use(self):
        self.need_zone()
        self.write('since_epoch', '1800000000\n')
        self.write('synchronized', '')
        system = FakeSystem(synced=True, probe={'/dev/nvme0n1p2': NTFS})
        self.mod.main(['x', 'rtc'], system)
        self.assertEqual(self.read('THINCLIENT_ADJTIME').splitlines()[-1], 'LOCAL')
        self.assertEqual(system.set_to, [])

    def test_windows_present_hardware_clock_unreadable(self):
        self.need_zone()
        system = FakeSystem(probe={'/dev/nvme0n1p2': MSR})
        self.mod.main(['x', 'rtc'], system)
        self.assertEqual(system.set_to, [])
        self.assertIn('could not be read', self.lines[-1])

    def test_thin_client_only_stays_utc(self):
        self.write('since_epoch', '1800000000\n')
        self.write('etc/adjtime', tcclock.ADJTIME['LOCAL'])
        system = FakeSystem(probe={'/dev/nvme0n1p1': VFAT, '/dev/nvme0n1p2': EXT4})
        self.mod.main(['x', 'rtc'], system)
        self.assertEqual(self.read('THINCLIENT_ADJTIME'), tcclock.ADJTIME['UTC'])
        self.assertEqual(system.set_to, [])
        self.assertIn('no Windows', self.lines[-1])

    def test_net_internet_time_in_use(self):
        system = FakeSystem(synced_after=1_800_000_006.0)
        self.mod.main(['x', 'net'], system)
        self.assertEqual(system.asked, [])
        self.assertEqual(system.set_to, [])
        self.assertEqual(self.lines[-1], 'the internet time is in use')

    def test_net_falls_back_to_our_server(self):
        self.write('etc/settings-source.json', json.dumps({'url': 'https://settings.example.com/s.json'}))
        self.write('etc/desk-url', DESK + '\n')
        # The PC is 5.5 h ahead; the server says the true time.
        now = 1_800_000_000.0
        true = now + 30 - 19800
        date = datetime.datetime.fromtimestamp(int(true), datetime.timezone.utc).strftime('%a, %d %b %Y %H:%M:%S GMT')
        system = FakeSystem(now=now, answers=[None, date])
        self.mod.main(['x', 'net'], system)
        self.assertEqual(system.asked, ['https://settings.example.com/s.json', DESK])
        self.assertEqual(len(system.set_to), 1)
        self.assertAlmostEqual(system.set_to[0], true + 0.5 + 0.1 + 0.2, delta=1.0)
        self.assertIn('set from our server (desk.example.com)', self.lines[-1])

    def test_net_server_agrees_no_step(self):
        self.write('etc/desk-url', DESK + '\n')
        self.write('etc/clock.json', json.dumps({'server_wait_seconds': 5}))
        now = 1_800_000_000.0
        date = datetime.datetime.fromtimestamp(int(now + 5), datetime.timezone.utc).strftime(
            '%a, %d %b %Y %H:%M:%S GMT')
        system = FakeSystem(now=now, answers=[date])
        self.mod.main(['x', 'net'], system)
        self.assertEqual(system.set_to, [])
        self.assertIn('matches our server', self.lines[-1])

    def test_net_nothing_answers_gives_up_quietly(self):
        self.write('etc/desk-url', DESK + '\n')
        system = FakeSystem()
        self.assertEqual(self.mod.main(['x', 'net'], system), 0)
        self.assertEqual(len(system.asked), self.mod.RETRIES)
        self.assertEqual(system.set_to, [])
        self.assertIn('clock stays as it is', self.lines[-1])

    def test_net_without_our_https_servers(self):
        self.write('etc/settings-source.json', json.dumps({'url': 'http://settings.example.com/s.json'}))
        system = FakeSystem()
        self.mod.main(['x', 'net'], system)
        self.assertEqual(system.asked, [])
        self.assertIn('no https address', self.lines[-1])

    def test_wait_setting_read_and_bounded(self):
        self.assertEqual(self.mod.server_wait(), 30)
        self.write('etc/clock.json', json.dumps({'server_wait_seconds': 120}))
        self.assertEqual(self.mod.server_wait(), 120)
        for bad in (1, 601, True, '30', None):
            self.write('etc/clock.json', json.dumps({'server_wait_seconds': bad}))
            self.assertEqual(self.mod.server_wait(), 30, bad)

    def test_a_failure_never_stops_the_start(self):
        class Broken(FakeSystem):
            def settle(self):
                raise RuntimeError('udev gone')
        self.assertEqual(self.mod.main(['x', 'rtc'], Broken()), 0)
        self.assertIn('rtc: RuntimeError', self.lines[-1])
        self.assertEqual(self.mod.main(['x'], FakeSystem()), 2)


class Settings(unittest.TestCase):
    def test_default_range_and_file(self):
        self.assertEqual(tcsettings.DEFAULTS['clock'], {'server_wait_seconds': 30})
        self.assertEqual(tc.DEFAULTS['clock'], tcsettings.DEFAULTS['clock'])
        self.assertEqual(tcsettings.LIMITS['clock.server_wait_seconds'], (5, 600))
        for bad in ({'server_wait_seconds': 4}, {'server_wait_seconds': 601}, {'server_wait_seconds': True},
                    {'server_wait_seconds': 2.5}, {'other': 1}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'desk_url': DESK, 'clock': bad})
        s = tcsettings.check({'desk_url': DESK, 'clock': {'server_wait_seconds': 600}})
        text, group = tcsettings.files(s)[tcsettings.CLOCK_FILE.lstrip('/')]
        self.assertEqual(json.loads(text), {'server_wait_seconds': 600})
        self.assertEqual(group, 'clock')
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'clock': {'server_wait_seconds': 3}})

    def test_left_out_of_the_signed_file_at_its_default(self):
        out = tc.leave_out_defaults(tcsettings.check({'desk_url': DESK}))
        self.assertNotIn('clock', out)
        out = tc.leave_out_defaults(tcsettings.check({'desk_url': DESK, 'clock': {'server_wait_seconds': 60}}))
        self.assertEqual(out['clock'], {'server_wait_seconds': 60})

    def test_an_older_image_ignores_the_group(self):
        ignored = []
        tcsettings.check({'desk_url': DESK, 'clock': {'server_wait_seconds': 60, 'later': 1}}, ignored)
        self.assertEqual(ignored, ['clock.later'])

    def test_settings_service_restarts_nothing(self):
        mod = load('thinclient_settings_clock', RFS / 'usr/local/sbin/thinclient-settings')
        self.assertEqual(mod.RESTART['clock'], [])


class Wiring(unittest.TestCase):
    def test_rtc_unit_runs_before_timesyncd(self):
        unit = (UNITS / 'thinclient-clock-rtc.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-clock rtc', unit)
        before = [line for line in unit.splitlines() if line.startswith('Before=')][0]
        self.assertIn('systemd-timesyncd.service', before)
        self.assertIn('time-set.target', before)
        self.assertIn('DefaultDependencies=no', unit)
        self.assertIn('WantedBy=sysinit.target', unit)

    def test_net_unit_blocks_nothing(self):
        unit = (UNITS / 'thinclient-clock-net.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-clock net', unit)
        self.assertIn('Type=exec', unit)
        self.assertNotIn('Before=', unit)
        self.assertIn('WantedBy=multi-user.target', unit)

    def test_image_enables_both_and_has_no_adjtime(self):
        script = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-clock"', script)
        self.assertIn('systemctl enable thinclient-clock-rtc.service thinclient-clock-net.service', script)
        self.assertIn('rm -f "$root/etc/adjtime"', script)
        self.assertFalse((RFS / 'etc/adjtime').exists())

    def test_nothing_writes_the_hardware_clock(self):
        for path in list((RFS / 'usr/local/sbin').iterdir()) + list(LIB.iterdir()) + [MODULE / 'customize.sh']:
            if path.is_file():
                text = path.read_text(encoding='utf-8', errors='replace')
                self.assertNotIn('--systohc', text, path.name)
                self.assertNotIn('RTC_SET_TIME', text, path.name)

    def test_support_report_carries_both(self):
        report = (RFS / 'usr/local/sbin/thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("'thinclient-clock-rtc', 'thinclient-clock-net'", report)


if __name__ == '__main__':
    unittest.main()
