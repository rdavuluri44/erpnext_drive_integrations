"""The build VM on a thin client (P279; owner, 16 December 2026: on by default, on demand, the admin only, nothing held
while idle). The signed settings (defaults, ranges, left out of the signed file at their defaults), the decision and its
order (switch, which thin clients, own disk never a stick, /dev/kvm, TC_BUILD and free space, the VM's image, the
admin's keys, memory), the shares and the ceilings, the free-space reading of a GPT, the QEMU command (no screen, no
shared folders, user network with the SSH forward on loopback, balloon, keys by fw_cfg, sandbox, run as tcbuild), the
firewall rules (loopback forward for the proxy's user only, the VM's traffic outside only, the build port on the
private-network interface only), the idle stop, the power-off waiting, the support report section, the private
network's rules and the unit files; since the merge with P287: the admins' keys from admin.ssh_keys, TC_BUILD made in
free space only, the VM's system fetched from the signed list, the join key handed over by the admin and its one trip
to the VM, the VM's slice. The image's own files are imported for real; the system is faked. Written with AI
assistance (Claude Code)."""
import importlib.machinery
import importlib.util
import json
import os
import re
import struct
import sys
import tempfile
import unittest
import uuid
import zlib
from pathlib import Path
from unittest import mock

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
import tcbuildvm  # noqa: E402
import tcpower  # noqa: E402
import tcsettings  # noqa: E402

KEY = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGnBxkKyb1vQ4vVLC8Uqf3HGt7dVyV9k6bYb5JZYvF2k admin@builder'
GB = 1000 ** 3


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def cfg(**over):
    out = dict(tcsettings.DEFAULTS['builds'], machines=[], skip_machines=[], admin_keys=[KEY])
    out.update(over)
    return out


IMAGE = {'dir': '/x/20261218-abc1234', 'version': '20261218-abc1234', 'kernel': '/x/v/vmlinuz',
         'initrd': '/x/v/initrd.img', 'system': '/x/v/system.qcow2', 'format': 'qcow2'}


def ready_facts(**over):
    out = {'selected': True, 'disk': '/dev/sda', 'internal': True, 'kvm': True, 'qemu': True,
           'build_part': '/dev/sda8', 'build_bytes': 64 * GB, 'free_bytes': None,
           'image': dict(IMAGE), 'mem_mb': 8192, 'threads': 4}
    out.update(over)
    return out


class Settings(unittest.TestCase):
    def test_defaults_and_ranges(self):
        b = tcsettings.check({})['builds']
        self.assertEqual(b, {'enabled': True, 'machines': [], 'skip_machines': [], 'memory_percent': 50,
                             'cpu_percent': 50, 'disk_gb': 60, 'idle_stop_minutes': 10, 'host_reserve_mb': 1792,
                             'give_back_minutes': 3})
        for key, low, high in (('memory_percent', 25, 75), ('cpu_percent', 10, 90), ('disk_gb', 30, 200),
                               ('idle_stop_minutes', 5, 120), ('host_reserve_mb', 1024, 16384),
                               ('give_back_minutes', 1, 15)):
            self.assertEqual(tcsettings.LIMITS['builds.' + key], (low, high))
            tcsettings.check({'builds': {key: low}})
            tcsettings.check({'builds': {key: high}})
            for bad in (low - 1, high + 1, True, '50'):
                with self.assertRaises(tcsettings.SettingsError):
                    tcsettings.check({'builds': {key: bad}})

    def test_machines_are_checked_and_keys_are_p287s(self):
        tcsettings.check({'builds': {'machines': ['thinclient-1a2b3c', '4d5e6f'], 'skip_machines': ['abcdef']}})
        for bad in ({'machines': ['x']}, {'machines': ['1a2b3c', '1a2b3c']}, {'skip_machines': [5]},
                    {'enabled': 'yes'}, {'admin_keys': [KEY]}, {'other': 1}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'builds': bad})
        # the build VM's keys are the admins' SSH keys (P287): one list, checked there
        tcsettings.check({'admin': {'ssh_keys': [KEY]}})
        for bad in (['-----BEGIN OPENSSH ' + 'PRIVATE KEY-----'], ['from="1.2.3.4" ' + KEY], [KEY + '\nssh-rsa AAAA'],
                    [KEY] * 11):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'admin': {'ssh_keys': bad}})

    def test_file_and_restart_group(self):
        s = tcsettings.check({'builds': {'cpu_percent': 30}, 'admin': {'ssh_keys': [KEY]}})
        text, group = tcsettings.files(s)['etc/thinclient/builds.json']
        self.assertEqual(group, 'builds')
        self.assertEqual(json.loads(text)['cpu_percent'], 30)
        self.assertNotIn('admin_keys', json.loads(text))
        text, group = tcsettings.files(s)[tcsettings.ADMIN_KEYS_FILE.lstrip('/')]
        self.assertEqual((text, group), (KEY + '\n', 'admin'))
        settings = (RFS / 'usr/local/sbin/thinclient-settings').read_text(encoding='utf-8')
        self.assertIn("'builds': [['systemctl', '--no-block', 'restart', 'thinclient-buildvm-check.service']]", settings)
        restart = load('thinclient_settings', RFS / 'usr/local/sbin/thinclient-settings').RESTART
        self.assertIn(['systemctl', '--no-block', 'restart', 'thinclient-ssh.service'], restart['admin'])   # P287's
        self.assertIn(['systemctl', '--no-block', 'restart', 'thinclient-buildvm-check.service'], restart['admin'])

    def test_left_out_of_the_signed_file_at_defaults(self):
        out = tc.leave_out_defaults(tcsettings.check({}))
        self.assertNotIn('builds', out)
        out = tc.leave_out_defaults(tcsettings.check({'builds': {'enabled': False}}))
        self.assertEqual(out['builds'], {'enabled': False})

    def test_profile_carries_the_group(self):
        self.assertEqual(tc.DEFAULTS['builds'], tcsettings.DEFAULTS['builds'])
        s = tc.check_profile({'builds': {'cpu_percent': 30}})
        self.assertEqual(s['builds']['cpu_percent'], 30)
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'builds': {'cpu_percent': 95}})

    def test_reading_the_file_keeps_values_in_range(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'builds.json')
            self.assertTrue(tcbuildvm.settings(path)['enabled'])          # no file: the defaults
            keys = os.path.join(d, 'admin_authorized_keys')
            with open(path, 'w', encoding='utf-8') as h:
                json.dump({'enabled': False, 'memory_percent': 99, 'cpu_percent': 1, 'idle_stop_minutes': 'x',
                           'machines': ['1a2b3c', 'bad'], 'admin_keys': [KEY]}, h)
            got = tcbuildvm.settings(path, keys)
            self.assertFalse(got['enabled'])
            self.assertEqual((got['memory_percent'], got['cpu_percent'], got['idle_stop_minutes']), (75, 10, 10))
            self.assertEqual(got['machines'], ['1a2b3c'])
            self.assertEqual(got['admin_keys'], [])        # builds.json's own keys are never taken
            Path(keys).write_text(KEY + '\nnonsense\n\n', encoding='utf-8')
            self.assertEqual(tcbuildvm.settings(path, keys)['admin_keys'], [KEY])
            self.assertEqual(tcbuildvm.admin_keys(keys), [KEY])


class Decision(unittest.TestCase):
    def test_ready(self):
        state, reason = tcbuildvm.decide(cfg(), ready_facts())
        self.assertEqual(state, tcbuildvm.READY)
        self.assertIn('2222', reason)

    def test_order_of_refusals(self):
        cases = [
            (cfg(enabled=False), ready_facts(), tcbuildvm.OFF, 'switched off'),
            (cfg(), ready_facts(selected=False), tcbuildvm.OFF, 'not for this thin client'),
            (cfg(), ready_facts(disk=''), tcbuildvm.REFUSED, 'not known'),
            (cfg(), ready_facts(internal=False, disk='/dev/sdb'), tcbuildvm.REFUSED, 'stick or USB disk'),
            (cfg(), ready_facts(kvm=False), tcbuildvm.REFUSED, '/dev/kvm'),
            (cfg(), ready_facts(qemu=False), tcbuildvm.REFUSED, 'QEMU'),
            (cfg(), ready_facts(build_part='', free_bytes=120 * GB), tcbuildvm.REFUSED, '120 GB free, enough'),
            (cfg(), ready_facts(build_part='', free_bytes=10 * GB), tcbuildvm.REFUSED, 'not enough'),
            (cfg(), ready_facts(build_part='', free_bytes=None), tcbuildvm.REFUSED, 'no GPT'),
            (cfg(), ready_facts(build_bytes=40 * GB), tcbuildvm.REFUSED, 'less than the 60 GB'),
            (cfg(admin_keys=[]), ready_facts(image=None), tcbuildvm.REFUSED, 'admin.ssh_keys'),
            (cfg(memory_percent=25), ready_facts(mem_mb=4096, image=None), tcbuildvm.REFUSED, 'too little memory'),
            (cfg(), ready_facts(image=None), tcbuildvm.REFUSED, "the build VM's system is not on TC_BUILD"),
        ]
        for c, facts, state, text in cases:
            got = tcbuildvm.decide(c, facts)
            self.assertEqual(got[0], state, (text, got))
            self.assertIn(text, got[1])

    def test_what_may_be_made_or_fetched(self):
        # the VM's system is fetched only when every other condition holds
        self.assertTrue(tcbuildvm.qualifies(cfg(), ready_facts(image=None)))
        for c, facts in ((cfg(admin_keys=[]), ready_facts(image=None)), (cfg(), ready_facts(image=None, kvm=False)),
                         (cfg(), ready_facts(image=None, internal=False)), (cfg(enabled=False), ready_facts()),
                         (cfg(), ready_facts(image=None, build_bytes=10 * GB))):
            self.assertFalse(tcbuildvm.qualifies(c, facts), facts)
        # TC_BUILD is made only when it is the first thing missing and the free space holds it
        self.assertTrue(tcbuildvm.wants_partition(cfg(), ready_facts(build_part='', free_bytes=61 * GB)))
        for c, facts in ((cfg(), ready_facts(build_part='', free_bytes=59 * GB)),
                         (cfg(), ready_facts(build_part='', free_bytes=None)),
                         (cfg(), ready_facts(free_bytes=100 * GB)),
                         (cfg(), ready_facts(build_part='', free_bytes=100 * GB, internal=False)),
                         (cfg(), ready_facts(build_part='', free_bytes=100 * GB, kvm=False)),
                         (cfg(skip_machines=['1a2b3c']), ready_facts(build_part='', free_bytes=100 * GB,
                                                                     selected=False)),
                         # no admin key or too little memory: nobody could use it, so no disk space is taken
                         (cfg(admin_keys=[]), ready_facts(build_part='', free_bytes=100 * GB, image=None)),
                         (cfg(memory_percent=25), ready_facts(build_part='', free_bytes=100 * GB, mem_mb=4096))):
            self.assertFalse(tcbuildvm.wants_partition(c, facts), facts)

    def test_off_looks_at_nothing(self):
        self.assertEqual(tcbuildvm.decide(cfg(enabled=False), {})[0], tcbuildvm.OFF)

    def test_which_thin_clients(self):
        self.assertTrue(tcbuildvm.selected(cfg(), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertTrue(tcbuildvm.selected(cfg(machines=['1a2b3c']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertTrue(tcbuildvm.selected(cfg(machines=['thinclient-1a2b3c']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertFalse(tcbuildvm.selected(cfg(machines=['4d5e6f']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertFalse(tcbuildvm.selected(cfg(skip_machines=['1a2b3c']), 'thinclient-1a2b3c', '1a2b3c'))
        self.assertFalse(tcbuildvm.selected(cfg(machines=['1a2b3c'], skip_machines=['thinclient-1a2b3c']),
                                            'thinclient-1a2b3c', '1a2b3c'))

    def test_machine_name_as_the_tailnet_names_it(self):
        with tempfile.TemporaryDirectory() as d:
            for name, mac in (('lo', '00:00:00:00:00:00'), ('enp1s0', '52:54:00:1a:2b:3c'), ('wlan0', 'aa:bb:cc:dd:ee:ff')):
                os.makedirs(os.path.join(d, name))
                Path(d, name, 'address').write_text(mac + '\n', encoding='utf-8')
            conf = os.path.join(d, 'tailnet.json')
            Path(conf).write_text('{"hostname_prefix": "tc"}', encoding='utf-8')
            self.assertEqual(tcbuildvm.machine(d, conf), ('tc-1a2b3c', '1a2b3c'))

    def test_shares(self):
        s = tcbuildvm.shares(cfg(memory_percent=50, cpu_percent=50), 8192, 4)
        self.assertEqual(s, {'memory_max_mb': 4096, 'guest_mb': 4096 - tcbuildvm.OVERHEAD_MB,
                             'night_max_mb': 8192 - 1792, 'night_guest_mb': 8192 - 1792 - tcbuildvm.OVERHEAD_MB,
                             'cpus': 2, 'cpu_quota': 200})
        # the night ceiling is never below the day share (a small PC, or a large reserve)
        s = tcbuildvm.shares(cfg(memory_percent=50, host_reserve_mb=8000), 8192, 4)
        self.assertEqual(s['night_max_mb'], 4096)
        self.assertEqual(tcbuildvm.properties(s, night=True)[1], 'MemoryMax=4096M')
        s = tcbuildvm.shares(cfg(cpu_percent=10), 8192, 2)
        self.assertEqual((s['cpus'], s['cpu_quota']), (1, 20))
        self.assertEqual(tcbuildvm.properties(s), ['CPUQuota=20%', 'MemoryMax=4096M', 'MemorySwapMax=0'])


def gpt(path, parts, sectors=4 * 1024 * 1024, names=None):
    """A small GPT disk image: parts = [(first, last)] sectors, with optional entry names."""
    entries = bytearray(128 * 128)
    for i, (first, last) in enumerate(parts):
        e = uuid.uuid4().bytes_le + uuid.uuid4().bytes_le + struct.pack('<QQQ', first, last, 0)
        if names:
            e += names[i].encode('utf-16-le')
        entries[i * 128:i * 128 + len(e)] = e
    head = bytearray(92)
    head[:8] = b'EFI PART'
    struct.pack_into('<IIIIQQQQ', head, 8, 0x10000, 92, 0, 0, 1, sectors - 1, 34, sectors - 34)
    head[56:72] = uuid.uuid4().bytes_le
    struct.pack_into('<QIII', head, 72, 2, 128, 128, zlib.crc32(bytes(entries)) & 0xffffffff)
    struct.pack_into('<I', head, 16, zlib.crc32(bytes(head)) & 0xffffffff)
    with open(path, 'wb') as h:
        h.write(b"\0" * 512)   # the protective MBR; the rest of the disk is never read
        h.seek(512)
        h.write(bytes(head))
        h.seek(1024)
        h.write(bytes(entries))


class Disk(unittest.TestCase):
    def test_largest_free_between_partitions(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'disk.img')
            mib = 2048   # sectors per MiB
            gpt(path, [(mib, 101 * mib - 1), (301 * mib, 401 * mib - 1)])   # 100 MiB, gap 200 MiB, 100 MiB, rest
            free = tcbuildvm.largest_free(path)
            rest = (4 * 1024 * 1024 - 34) * 512 // tcbuildvm.MIB * tcbuildvm.MIB - 401 * tcbuildvm.MIB
            self.assertEqual(free, max(200 * tcbuildvm.MIB, rest))
            gpt(path, [(mib, 2047 * mib - 1)])
            self.assertLess(tcbuildvm.largest_free(path), 2 * tcbuildvm.MIB)

    def test_no_gpt(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'mbr.img')
            Path(path).write_bytes(b'\0' * 8192)
            self.assertIsNone(tcbuildvm.largest_free(path))
            self.assertIsNone(tcbuildvm.largest_free(os.path.join(d, 'missing')))

    def test_internal_disk_and_sizes(self):
        with tempfile.TemporaryDirectory() as d:
            for name, removable in (('sda', '0'), ('sdb', '1')):
                os.makedirs(os.path.join(d, name))
                Path(d, name, 'removable').write_text(removable + '\n', encoding='ascii')
            os.makedirs(os.path.join(d, 'sda8'))
            Path(d, 'sda8', 'size').write_text(str(125000000) + '\n', encoding='ascii')
            self.assertTrue(tcbuildvm.disk_internal('/dev/sda', d))
            self.assertFalse(tcbuildvm.disk_internal('/dev/sdb', d))
            self.assertFalse(tcbuildvm.disk_internal('/dev/sdc', d))
            self.assertFalse(tcbuildvm.disk_internal('', d))
            self.assertEqual(tcbuildvm.partition_bytes('/dev/sda8', d), 125000000 * 512)

    def test_image_info(self):
        v = '20261218-abc1234'
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(tcbuildvm.image_info(d))
            Path(d, 'image.json').write_text(json.dumps({'version': v}), encoding='utf-8')
            self.assertIsNone(tcbuildvm.image_info(d))       # its folder is missing
            os.makedirs(os.path.join(d, v))
            for name in tcbuildvm.IMAGE_FILES[:2]:
                Path(d, v, name).write_bytes(b'x')
            self.assertIsNone(tcbuildvm.image_info(d))       # not complete
            Path(d, v, 'system.qcow2').write_bytes(b'x')
            got = tcbuildvm.image_info(d)
            self.assertEqual(got, {'dir': os.path.join(d, v), 'version': v, 'kernel': os.path.join(d, v, 'vmlinuz'),
                                   'initrd': os.path.join(d, v, 'initrd.img'),
                                   'system': os.path.join(d, v, 'system.qcow2'), 'format': 'qcow2'})
            for bad in ({'version': '../etc'}, {'version': 'b1'}, ['x'], {'file': 'builder.img'}):
                Path(d, 'image.json').write_text(json.dumps(bad), encoding='utf-8')
                self.assertIsNone(tcbuildvm.image_info(d))
            os.makedirs(os.path.join(d, '20261201-old0001'))
            os.makedirs(os.path.join(d, 'lost+found'))
            self.assertEqual(tcbuildvm.stale_versions(d, {v}), ['20261201-old0001'])

    def test_signed_list_shape(self):
        entry = {'size': 10, 'sha256': 'a' * 64}
        good = {'version': '20261218-abc1234', 'files': {n: dict(entry) for n in tcbuildvm.IMAGE_FILES}}
        self.assertTrue(tcbuildvm.builder_list_ok(good))
        for change in ({'version': 'x'}, {'files': {'vmlinuz': entry}},
                       {'files': dict(good['files'], extra=entry)},
                       {'files': dict(good['files'], vmlinuz={'size': 0, 'sha256': 'a' * 64})},
                       {'files': dict(good['files'], vmlinuz={'size': 10 ** 9, 'sha256': 'a' * 64})},
                       {'files': dict(good['files'], vmlinuz={'size': True, 'sha256': 'a' * 64})},
                       {'files': dict(good['files'], vmlinuz={'size': 10, 'sha256': 'A' * 64})}):
            self.assertFalse(tcbuildvm.builder_list_ok(dict(good, **change)), change)
        self.assertFalse(tcbuildvm.builder_list_ok(None))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, 'f')
            path.write_bytes(b'hello')
            import hashlib
            ok = {'size': 5, 'sha256': hashlib.sha256(b'hello').hexdigest()}
            self.assertTrue(tcbuildvm.file_matches(str(path), ok))
            self.assertFalse(tcbuildvm.file_matches(str(path), dict(ok, size=6)))
            self.assertFalse(tcbuildvm.file_matches(str(path), dict(ok, sha256='0' * 64)))
            self.assertFalse(tcbuildvm.file_matches(os.path.join(d, 'missing'), ok))

    def test_partition_in_free_space_only(self):
        mib = 2048
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'disk.img')
            # 100 MiB, then a 200 MiB gap, then 100 MiB, then the rest of the 2 GiB disk free
            gpt(path, [(mib, 101 * mib - 1), (301 * mib, 401 * mib - 1)])
            start, end = tcbuildvm.largest_gap(path)
            self.assertEqual(start, 401 * tcbuildvm.MIB)
            self.assertEqual(end % tcbuildvm.MIB, 0)
            # the plan stays inside that gap, from a MiB boundary, exactly the size asked for
            with mock.patch.object(tcbuildvm, 'GB', tcbuildvm.MIB):      # disk_gb counted in MiB for a small disk
                first, last = tcbuildvm.plan_partition(start, end, 1000)
                self.assertEqual(first, 401 * mib)
                self.assertEqual(last - first + 1, 1000 * mib)
                self.assertLessEqual((last + 1) * 512, end)
                self.assertIsNone(tcbuildvm.plan_partition(start, end, 5000))
            # the first partition is never part of the plan: the gap starts after every used sector
            gpt(path, [(mib, 2047 * mib - 1)])
            gap = tcbuildvm.largest_gap(path)
            self.assertTrue(gap is None or gap[0] >= 2047 * mib * 512)
            Path(path).write_bytes(b'\0' * 8192)
            self.assertIsNone(tcbuildvm.largest_gap(path))

    def test_partition_commands_add_one_entry(self):
        cmds = tcbuildvm.partition_commands('/dev/nvme0n1', 2048, 4095)
        self.assertEqual(cmds[0], ['sgdisk', '--new=0:2048:4095', '--change-name=0:TC_BUILD', '--typecode=0:8300',
                                   '/dev/nvme0n1'])
        self.assertEqual(cmds[1][:3], ['partx', '--add', '--nr'])
        text = ' '.join(' '.join(c) for c in cmds)
        for never in ('--zap', '-o ', '--clear', '--delete', '-d ', '--move', 'resize', 'partprobe', 'BLKRRPART'):
            self.assertNotIn(never, text)
        self.assertEqual(tcbuildvm.partition_device('/dev/nvme0n1', 5), '/dev/nvme0n1p5')
        self.assertEqual(tcbuildvm.partition_device('/dev/sda', 5), '/dev/sda5')
        self.assertEqual(tcbuildvm.partition_device('/dev/mmcblk0', 2), '/dev/mmcblk0p2')

    def test_partition_number_by_name(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'disk.img')
            gpt(path, [(2048, 4095), (4096, 8191)], names=['TC_DATA', 'TC_BUILD'])
            self.assertEqual(tcbuildvm.partition_number(path, 'TC_BUILD'), 2)
            self.assertEqual(tcbuildvm.partition_number(path, 'TC_VAULT'), 0)

    def test_data_disk_size(self):
        self.assertEqual(tcbuildvm.data_bytes(60 * GB), 40 * GB // tcbuildvm.MIB * tcbuildvm.MIB)
        self.assertEqual(tcbuildvm.data_bytes(25 * GB), 10 * GB // tcbuildvm.MIB * tcbuildvm.MIB)


class Running(unittest.TestCase):
    def test_qemu_command(self):
        share = tcbuildvm.shares(cfg(), 8192, 4)
        cmd = tcbuildvm.qemu_command(share, IMAGE, '/run/x/data.img')
        text = ' '.join(cmd)
        # QEMU gets the night memory; the balloon takes it down to the day share while someone is signed in
        for part in ('accel=kvm', '-smp 2', f"-m {share['night_guest_mb']}M", 'deflate-on-oom=on', '-nodefaults', '-display none', '-vga none',
                     '-kernel /x/v/vmlinuz', '-initrd /x/v/initrd.img', 'root=/dev/vda rw',
                     'file=/x/v/system.qcow2,format=qcow2,if=virtio', 'file=/run/x/data.img,format=raw,if=virtio',
                     'hostfwd=tcp:127.0.0.1:22220-:22', 'virtio-balloon-pci,free-page-reporting=on',
                     'opt/in.unformat.builder/authorized_keys', 'opt/in.unformat.builder/hostname',
                     '-sandbox on', '-run-with user=tcbuild', '-monitor none', f'-serial file:{tcbuildvm.CONSOLE_FILE}'):
            self.assertIn(part, text)
        for never in ('virtfs', '-virtfs', 'hostfwd=tcp::', 'hostfwd=tcp:0.0.0.0', '-vnc', '-spice', 'usb', '9p',
                      'opt/in.unformat.builder/join'):
            self.assertNotIn(never, text)
        # a pending join goes as a file the VM reads once; the key is never on QEMU's command line
        cmd = tcbuildvm.qemu_command(share, IMAGE, '/run/x/data.img', join='/run/x/join.json')
        self.assertIn('name=opt/in.unformat.builder/join,file=/run/x/join.json', ' '.join(cmd))
        self.assertLess(cmd.index('-fw_cfg'), cmd.index('-sandbox'))

    def test_join_record(self):
        key = 'a1b2' * 12
        rec = tcbuildvm.join_record(key + '\n', 'https://net.example.test', 100)
        self.assertEqual(rec, {'login_server': 'https://net.example.test', 'key': key, 'time': 100})
        for bad in ('', 'short', key + '\n' + key, key + ' x', 'key;rm', '-' + key):
            self.assertIsNone(tcbuildvm.join_record(bad, 'https://net.example.test', 1), bad)
        self.assertIsNone(tcbuildvm.join_record(key, 'http://net.example.test', 1))
        self.assertIsNone(tcbuildvm.join_record(key, '', 1))
        self.assertEqual(tcbuildvm.builder_name('1a2b3c'), 'builder-1a2b3c')

    def test_firewall(self):
        rules = tcbuildvm.firewall_rules(990, 991)
        self.assertIn('tcp dport 22220 ct state new meta skuid != 991 reject', rules)
        self.assertIn('meta skuid 990 jump guard', rules)
        guard = rules[rules.index('chain guard'):]
        self.assertLess(guard.index('ct state established,related accept'), guard.index('@no_v4'))
        self.assertIn('127.0.0.0/8', rules)
        self.assertIn('100.64.0.0/10', rules)
        self.assertIn('oifname "tailscale0" reject', rules)
        self.assertIn('tcp dport 2222 iifname != "tailscale0" drop', tcbuildvm.input_rules())

    def test_keys_file(self):
        self.assertEqual(tcbuildvm.keys_text(cfg(admin_keys=[KEY, KEY.replace('admin@', 'b@')])).count('\n'), 2)

    def test_idle_stop(self):
        state, stop = tcbuildvm.idle_step({}, 1000, True, 0, 0, 10)
        self.assertFalse(stop)
        # a connection open: in use
        state, stop = tcbuildvm.idle_step(state, 1600, True, 1, 1000, 10)
        self.assertEqual(state['last_active'], 1600)
        # working (more than BUSY_PERCENT of a thread) without a connection: in use
        state, stop = tcbuildvm.idle_step(state, 1660, True, 0, 1000 + 30 * 10 ** 6, 10)
        self.assertEqual(state['last_active'], 1660)
        # quiet: stops only once idle_stop_minutes have passed
        state, stop = tcbuildvm.idle_step(state, 2200, True, 0, 1000 + 30 * 10 ** 6 + 1000, 10)
        self.assertFalse(stop)
        state, stop = tcbuildvm.idle_step(state, 2260, True, 0, 1000 + 30 * 10 ** 6 + 2000, 10)
        self.assertTrue(stop)
        self.assertEqual(tcbuildvm.idle_step(state, 2300, False, 0, None, 10), ({}, False))

    def test_an_idle_vms_own_upkeep_is_not_work(self):
        # 18 December 2026: an idle VM used about 10 % of a thread in the virtual PC and was never stopped
        state, stop = tcbuildvm.idle_step({}, 0, True, 0, 0, 5)
        usage = 0
        for minute in range(1, 7):
            usage += int(0.2 * 60 * 10 ** 6)          # 20 % of one thread, every minute
            state, stop = tcbuildvm.idle_step(state, minute * 60, True, 0, usage, 5)
        self.assertTrue(stop)
        state, stop = tcbuildvm.idle_step({}, 0, True, 0, 0, 5)
        usage = 0
        for minute in range(1, 7):
            usage += int(0.9 * 60 * 10 ** 6)          # a build: most of a thread
            state, stop = tcbuildvm.idle_step(state, minute * 60, True, 0, usage, 5)
        self.assertFalse(stop)

    def test_cpu_usage(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(tcbuildvm.cpu_usage(d))
            Path(d, 'cpu.stat').write_text('usage_usec 12345\nuser_usec 1\n', encoding='ascii')
            self.assertEqual(tcbuildvm.cpu_usage(d), 12345)

    def test_power_off_waits_while_it_runs(self):
        self.assertIn('thinclient-buildvm.service', tcpower.BUSY_UNITS)
        power = {'screen_off_minutes': 10, 'poweroff_minutes': 60}
        out = tcpower.decide(power, {'signed_in': False, 'idle_seconds': 3 * 3600}, busy=True)
        self.assertEqual(out, {'screen_off': True, 'notice_left': None, 'poweroff': False})


class Report(unittest.TestCase):
    def test_section(self):
        text = tcbuildvm.report(cfg(), ready_facts(build_part='', free_bytes=None, image=None, internal=False,
                                                    disk='/dev/sdb'),
                                tcbuildvm.REFUSED, 'started from a stick', False, False)
        for line in ('switched on: yes', 'virtualization (/dev/kvm): present', 'started from: a stick or USB disk',
                     'no TC_BUILD', 'VM disk image: none', 'admin SSH keys (admin.ssh_keys): 1',
                     "join key waiting for the VM's next start: no", 'waiting for the admin',
                     'VM running: no (nothing held)', 'why not: started from a stick'):
            self.assertIn(line, text)
        text = tcbuildvm.report(cfg(), ready_facts(), tcbuildvm.READY, 'x', True, True, '2026-12-16T20:00:00+0530')
        self.assertIn('VM running: yes since 2026-12-16', text)
        self.assertNotIn('why not', text)
        report = (RFS / 'usr/local/sbin/thinclient-support-report').read_text(encoding='utf-8')
        self.assertIn("== Build VM (P279) ==", report)
        self.assertIn("'thinclient-buildvm-proxy@*'", report)

    def test_script_commands(self):
        script = load('thinclient_buildvm', RFS / 'usr/local/sbin/thinclient-buildvm')
        self.assertEqual(script.main(['x']), 2)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(tcsettings, 'BUILDS_FILE', os.path.join(d, 'builds.json')), \
                mock.patch.object(tcbuildvm, 'RUN', d), mock.patch.object(tcbuildvm, 'STATUS_FILE',
                                                                         os.path.join(d, 'status.json')), \
                mock.patch.object(script, 'run') as run, mock.patch('builtins.print'):
            Path(d, 'builds.json').write_text('{"enabled": false}', encoding='utf-8')
            run.return_value.stdout = 'enabled-runtime\n'   # the socket was turned on earlier in this start
            self.assertEqual(script.main(['x', 'check']), 0)
            status = json.loads(Path(d, 'status.json').read_text(encoding='utf-8'))
            self.assertEqual(status['state'], tcbuildvm.OFF)
            calls = [c.args[0] for c in run.call_args_list]
            self.assertIn(['systemctl', 'disable', '--runtime', tcbuildvm.SOCKET_UNIT], calls)
            self.assertFalse([c for c in calls if c[:2] == ['nft', '-f']])
            run.reset_mock()
            run.return_value.stdout = 'disabled\ninactive\ninactive\n'   # nothing was on: no reload, no stop
            self.assertEqual(script.main(['x', 'check']), 0)
            calls = [c.args[0] for c in run.call_args_list]
            self.assertFalse([c for c in calls if c[1:2] in (['disable'], ['stop'])])
            run.reset_mock()
            self.assertEqual(script.main(['x', 'run']), 0)     # off: QEMU is never started
            self.assertFalse([c.args[0] for c in run.call_args_list if c.args[0][:2] == ['systemctl', 'set-property']])


class Units(unittest.TestCase):
    def unit(self, name):
        return (UNITS / name).read_text(encoding='utf-8')

    def test_unit_files_are_well_formed(self):
        # every line before the first section is a comment (systemd warns about anything else), and no line of text
        # outside a comment lacks its key=value or section form
        for path in sorted(UNITS.glob('thinclient-buildvm*')) + [UNITS / 'tcbuildvm.slice']:
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if not line.strip() or line.startswith('#'):
                    continue
                self.assertRegex(line, r'^(\[[A-Za-z]+\]|[A-Za-z]+=.*)$', f'{path.name}:{number}')

    def test_socket_on_the_private_network_only(self):
        sock = self.unit('thinclient-buildvm-proxy.socket')
        self.assertIn('ListenStream=2222\n', sock)
        self.assertIn('BindToDevice=tailscale0', sock)
        self.assertIn('Accept=yes', sock)
        self.assertIn('BindsTo=sys-subsystem-net-devices-tailscale0.device', sock)
        # Accept=yes: systemd starts <socket name>@.service for each connection
        self.assertTrue((UNITS / 'thinclient-buildvm-proxy@.service').exists())
        self.assertEqual(tcbuildvm.SOCKET_UNIT, 'thinclient-buildvm-proxy.socket')
        self.assertEqual(tcbuildvm.PORT, 2222)

    def test_vm_service_lowest_priority_and_not_at_boot(self):
        vm = self.unit('thinclient-buildvm.service')
        for line in ('CPUWeight=idle', 'Nice=19', 'IOSchedulingClass=idle', 'MemorySwapMax=0', 'OOMScoreAdjust=1000',
                     'PrivateMounts=yes', 'ExecStop=/usr/local/sbin/thinclient-buildvm stop',
                     'ExecStartPost=-/usr/local/sbin/thinclient-buildvm started',
                     'Wants=thinclient-buildvm-idle.timer', 'Slice=tcbuildvm.slice'):
            self.assertIn(line, vm)
        # the build VM's slice is at the top level (idle against the kiosk, the PC's services and P281's desks)
        self.assertEqual(tcbuildvm.SLICE, 'tcbuildvm.slice')
        self.assertNotIn('-', tcbuildvm.SLICE[:-len('.slice')])     # top level: systemd nests slices at each dash
        slice_unit = self.unit('tcbuildvm.slice')
        for line in ('CPUWeight=idle', 'IOWeight=1', 'MemoryLow=0'):
            self.assertIn(line + '\n', slice_unit)
        self.assertEqual(tcbuildvm.CGROUP, '/sys/fs/cgroup/tcbuildvm.slice/thinclient-buildvm.service')
        fetch = self.unit('thinclient-buildvm-fetch.service')
        for line in ('Slice=tcbuildvm.slice', 'CPUWeight=idle', 'IOSchedulingClass=idle', 'Nice=19',
                     'PrivateMounts=yes', 'ExecStart=/usr/local/sbin/thinclient-buildvm fetch'):
            self.assertIn(line, fetch)
        timer = self.unit('thinclient-buildvm-fetch.timer')
        self.assertIn('OnUnitActiveSec=24h', timer)
        for unit in (timer, self.unit('thinclient-buildvm-idle.timer')):
            for mode in ('install', 'remove', 'makestick', 'erase', 'reset', 'check'):
                self.assertIn(f'ConditionKernelCommandLine=!tc_mode={mode}\n', unit)
        self.assertNotIn('[Install]', vm)
        self.assertIn('PartOf=thinclient-buildvm.service', self.unit('thinclient-buildvm-idle.timer'))
        proxy = self.unit('thinclient-buildvm-proxy@.service')
        self.assertIn('User=tcbuildproxy', proxy)
        self.assertIn('Requires=thinclient-buildvm.service', proxy)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-buildvm-check.service', customize)
        self.assertIn('systemctl enable thinclient-buildvm-fetch.timer', customize)
        self.assertNotRegex(customize, r'systemctl enable [^\n]*thinclient-buildvm(\.service|\.socket)')
        for user in ('tcbuild', 'tcbuildproxy'):
            self.assertRegex(customize, r'useradd --system [^\n]* ' + user + r'\n')
        self.assertIn("'qemu-system-x86'", (MODULE / 'thinclient.py').read_text(encoding='utf-8'))

    def test_private_network_rule(self):
        text = (ROOT / 'integrations/headscale/policy.hujson').read_text(encoding='utf-8')
        policy = json.loads(re.sub(r'^\s*//.*$', '', text, flags=re.M))
        self.assertEqual(policy['tagOwners']['tag:admin-builder'], ['group:admins'])
        self.assertEqual(policy['tagOwners']['tag:builder'], ['group:admins'])
        rules = [r for r in policy['acls'] if any(d.endswith(':2222') for d in r['dst'])]
        self.assertEqual(rules, [{'action': 'accept', 'src': ['tag:admin-builder'], 'dst': ['tag:thinclient:2222']}])
        builder = [r for r in policy['acls'] if 'tag:admin-builder' in r['src']]
        self.assertEqual(builder, rules + [{'action': 'accept', 'src': ['tag:admin-builder'],
                                            'dst': ['tag:builder:22']}])
        # a build VM reaches nothing: it is never a source, and only the admin's build machines reach it
        self.assertFalse([r for r in policy['acls'] if 'tag:builder' in r['src']])
        self.assertEqual([r for r in policy['acls'] if any(d.startswith('tag:builder:') for d in r['dst'])],
                         builder[1:])


class Ok:
    def __init__(self, stdout='', returncode=0, stderr=''):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


class ScriptFlows(unittest.TestCase):
    """The script's own steps with the system faked: TC_BUILD made, the VM's system fetched and checked, the join key
    handed over and passed on once."""
    def setUp(self):
        self.script = load('thinclient_buildvm_flows', RFS / 'usr/local/sbin/thinclient-buildvm')
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.addCleanup(self.tmp.cleanup)
        self.mount = os.path.join(self.d, 'disk')
        os.makedirs(self.mount)
        self.patches = [mock.patch.object(tcbuildvm, name, value) for name, value in (
            ('MOUNT', self.mount), ('RUN', self.d), ('STATUS_FILE', os.path.join(self.d, 'status.json')),
            ('KEYS_FILE', os.path.join(self.d, 'authorized_keys')), ('HOSTNAME_FILE', os.path.join(self.d, 'hostname')),
            ('JOIN_RUN_FILE', os.path.join(self.d, 'join.json')), ('TAILNET_CONF', os.path.join(self.d, 'tailnet.json')),
            ('MEMORY_FILE', os.path.join(self.d, 'memory.json')), ('IDLE_FILE', os.path.join(self.d, 'idle.json')))]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.calls = []

    def fake_run(self, answers=None):
        answers = answers or {}

        def run(command, **kw):
            self.calls.append(command)
            for prefix, answer in answers.items():
                if ' '.join(command).startswith(prefix):
                    return answer
            return Ok('inactive\n')
        return run

    def test_make_partition_in_free_space(self):
        disk = os.path.join(self.d, 'disk.img')
        gpt(disk, [(2048, 206847)])
        with mock.patch.object(self.script, 'run', self.fake_run({'blkid': Ok('')})), \
                mock.patch.object(tcbuildvm, 'partition_number', lambda *a: 2), \
                mock.patch.object(self.script.os.path, 'exists', lambda p: True), \
                mock.patch.object(tcbuildvm, 'GB', tcbuildvm.MIB), mock.patch('builtins.print'):
            made = self.script.make_partition(cfg(disk_gb=500), {'disk': disk, 'sector': 512})
        self.assertTrue(made)
        sgdisk = [c for c in self.calls if c[0] == 'sgdisk']
        self.assertEqual(len(sgdisk), 1)
        first, last = (int(x) for x in sgdisk[0][1].split(':')[1:])
        self.assertGreater(first, 206847)                     # after the partition that is there, never over it
        self.assertEqual((last - first + 1) * 512, 500 * tcbuildvm.MIB)
        self.assertEqual([c[0] for c in self.calls if c[0] in ('sgdisk', 'partx', 'mkfs.ext4')],
                         ['sgdisk', 'partx', 'mkfs.ext4'])
        self.assertIn(disk + '2', [c for c in self.calls if c[0] == 'mkfs.ext4'][0])

    def test_no_partition_without_room_and_never_formats_a_filesystem(self):
        disk = os.path.join(self.d, 'disk.img')
        gpt(disk, [(2048, 206847)])
        with mock.patch.object(self.script, 'run', self.fake_run()), mock.patch('builtins.print'):
            self.assertFalse(self.script.make_partition(cfg(disk_gb=60), {'disk': disk, 'sector': 512}))
        self.assertFalse([c for c in self.calls if c[0] == 'sgdisk'])
        self.calls.clear()
        with mock.patch.object(self.script, 'run', self.fake_run({'blkid': Ok('ntfs\n'), 'mount': Ok()})), \
                mock.patch.object(self.script, 'mounted', lambda p: False), mock.patch('builtins.print'):
            self.script.mount_build('/dev/sda5')
        self.assertFalse([c for c in self.calls if c[0].startswith('mkfs')])

    def publish(self, version='20261218-abc1234', tamper=False):
        import hashlib
        site = os.path.join(self.d, 'site')
        os.makedirs(os.path.join(site, 'builder', version))
        files = {}
        for name in tcbuildvm.IMAGE_FILES:
            blob = (name * 100).encode()
            Path(site, 'builder', version, name).write_bytes(blob + (b'!' if tamper and name == 'system.qcow2' else b''))
            files[name] = {'size': len(blob), 'sha256': hashlib.sha256(blob).hexdigest()}
        Path(site, 'builder', 'latest.json').write_text(json.dumps({'version': version, 'files': files}),
                                                        encoding='utf-8')
        Path(site, 'builder', 'latest.json.sig').write_bytes(b'sig')
        conf = os.path.join(self.d, 'update.json')
        Path(conf).write_text(json.dumps({'update_url': Path(site).as_uri()}), encoding='utf-8')
        return conf

    def fetch(self, conf, gpgv=0):
        found = ready_facts(image=tcbuildvm.image_info(self.mount))
        with mock.patch.object(self.script, 'decision', lambda: (cfg(), found, tcbuildvm.REFUSED, 'x')), \
                mock.patch.object(self.script, 'UPDATE_CONF', conf), \
                mock.patch.object(self.script, 'run', self.fake_run({'gpgv': Ok(returncode=gpgv)})), \
                mock.patch('builtins.print'):
            return self.script.cmd_fetch()

    def test_fetch_checked_then_named(self):
        conf = self.publish()
        self.assertEqual(self.fetch(conf), 0)
        self.assertTrue([c for c in self.calls if c[0] == 'gpgv'])
        info = tcbuildvm.image_info(self.mount)
        self.assertEqual(info['version'], '20261218-abc1234')
        self.assertIn(['systemctl', 'restart', '--no-block', 'thinclient-buildvm-check.service'], self.calls)
        self.calls.clear()
        self.assertEqual(self.fetch(conf), 0)            # the newest already: nothing fetched, nothing restarted
        self.assertNotIn(['systemctl', 'restart', '--no-block', 'thinclient-buildvm-check.service'], self.calls)

    def test_fetch_refuses_a_bad_signature_or_file(self):
        conf = self.publish()
        self.assertEqual(self.fetch(conf, gpgv=1), 3)
        self.assertIsNone(tcbuildvm.image_info(self.mount))
        conf = self.publish(version='20261218-bad0001', tamper=True)
        self.assertEqual(self.fetch(conf), 3)
        self.assertIsNone(tcbuildvm.image_info(self.mount))
        self.assertFalse(os.path.exists(os.path.join(self.mount, '20261218-bad0001')))

    def test_fetch_not_when_the_pc_does_not_qualify(self):
        conf = self.publish()
        found = ready_facts(image=None, kvm=False)
        with mock.patch.object(self.script, 'decision', lambda: (cfg(), found, tcbuildvm.REFUSED, 'no kvm')), \
                mock.patch.object(self.script, 'UPDATE_CONF', conf), \
                mock.patch.object(self.script, 'run', self.fake_run()), mock.patch('builtins.print'):
            self.assertEqual(self.script.cmd_fetch(), 0)
        self.assertFalse([c for c in self.calls if c[0] == 'gpgv'])
        self.assertIsNone(tcbuildvm.image_info(self.mount))

    def test_join_kept_root_only_and_never_shown(self):
        key = 'f0e1' * 12
        Path(self.d, 'tailnet.json').write_text('{"login_server": "https://net.example.test"}', encoding='utf-8')
        where = os.path.join(self.d, 'mnt')
        os.makedirs(where)
        out = []
        with mock.patch.object(self.script, 'facts', lambda c: dict(ready_facts(), short='1a2b3c')), \
                mock.patch.object(self.script, 'run', self.fake_run({'mount': Ok(), 'umount': Ok()})), \
                mock.patch.object(self.script.tempfile, 'mkdtemp', lambda **kw: where), \
                mock.patch.object(self.script.os, 'rmdir', lambda p: None), \
                mock.patch.object(self.script.sys, 'stdin', mock.Mock(read=lambda n: key + '\n')), \
                mock.patch('builtins.print', lambda *a, **k: out.append(' '.join(map(str, a)))):
            self.assertEqual(self.script.main(['x', 'join']), 0)
        record = json.loads(Path(where, tcbuildvm.JOIN_FILE).read_text(encoding='utf-8'))
        self.assertEqual((record['key'], record['login_server']), (key, 'https://net.example.test'))
        if os.name == 'posix':
            self.assertEqual(os.stat(os.path.join(where, tcbuildvm.JOIN_FILE)).st_mode & 0o777, 0o600)
        self.assertFalse([line for line in out if key[:8] in line])
        self.assertFalse([c for c in self.calls if any(key in str(a) for a in c)])
        self.assertTrue(any('builder-1a2b3c' in line for line in out))
        self.assertIn(['systemctl', 'restart', '--no-block', 'thinclient-buildvm-check.service'], self.calls)
        with mock.patch.object(self.script.sys, 'stdin', mock.Mock(read=lambda n: 'not a key at all; rm -rf\n')), \
                mock.patch.object(self.script, 'facts', lambda c: ready_facts()), mock.patch('builtins.print'):
            self.assertEqual(self.script.main(['x', 'join']), 1)
        self.assertEqual(self.script.main(['x', 'join', key]), 2)       # never as an argument

    def test_run_passes_the_key_once(self):
        key = 'c0ffee12' * 6
        Path(self.mount, tcbuildvm.JOIN_FILE).write_text(json.dumps({'login_server': 'https://n.example.test',
                                                                     'key': key, 'time': 1}), encoding='utf-8')
        fake_pwd = mock.Mock(getpwnam=lambda name: mock.Mock(pw_uid=990))
        found = dict(ready_facts(), short='1a2b3c', fs_bytes=60 * tcbuildvm.MIB)
        with mock.patch.dict(sys.modules, {'pwd': fake_pwd}), mock.patch.object(tcbuildvm, 'GB', tcbuildvm.MIB), \
                mock.patch.object(self.script, 'decision', lambda: (cfg(), found, tcbuildvm.READY, 'ok')), \
                mock.patch.object(self.script, 'night_now', lambda: False), \
                mock.patch.object(self.script, 'run', self.fake_run()), \
                mock.patch.object(self.script.os, 'execv') as execv, mock.patch('builtins.print'):
            self.script.cmd_run()
        command = execv.call_args.args[1]
        self.assertIn(f'name=opt/in.unformat.builder/join,file={tcbuildvm.JOIN_RUN_FILE}', ' '.join(command))
        self.assertFalse([a for a in command if key in a])                   # never on QEMU's command line
        self.assertFalse(os.path.exists(os.path.join(self.mount, tcbuildvm.JOIN_FILE)))   # gone from TC_BUILD
        self.assertEqual(json.loads(Path(tcbuildvm.JOIN_RUN_FILE).read_text(encoding='utf-8'))['key'], key)
        self.assertEqual(Path(tcbuildvm.HOSTNAME_FILE).read_text(encoding='utf-8'), 'builder-1a2b3c\n')
        data = os.path.join(self.mount, tcbuildvm.DATA_FILE)
        with mock.patch.object(tcbuildvm, 'GB', tcbuildvm.MIB):    # sized in MiB here: no sparse files on every system
            self.assertEqual(os.path.getsize(data), tcbuildvm.data_bytes(60 * tcbuildvm.MIB))
        self.assertEqual(Path(tcbuildvm.KEYS_FILE).read_text(encoding='utf-8'), KEY + '\n')
        # someone is signed in: the ceiling is the day share, and the VM is taken down to it once QEMU runs
        sets = [c for c in self.calls if c[:2] == ['systemctl', 'set-property']]
        self.assertIn('MemoryMax=4096M', sets[0])
        self.assertIn('MemorySwapMax=0', sets[0])
        self.assertEqual(json.loads(Path(tcbuildvm.MEMORY_FILE).read_text(encoding='utf-8'))['want'], 'day')
        # once QEMU runs, the copy in memory goes too
        sent = []

        def qmp(cmds):
            sent.extend(cmds)
            return [{'return': {'status': 'running'}}]
        with mock.patch.object(self.script, 'qmp', qmp), mock.patch.object(tcbuildvm, 'memory_mb', lambda: 8192), \
                mock.patch('builtins.print'):
            self.assertEqual(self.script.cmd_started(), 0)
        self.assertFalse(os.path.exists(tcbuildvm.JOIN_RUN_FILE))
        balloon = [c for c in sent if isinstance(c, dict) and c['execute'] == 'balloon']
        self.assertEqual(len(balloon), 1)
        self.assertEqual(balloon[0]['arguments']['value'], (4096 - tcbuildvm.OVERHEAD_MB) * tcbuildvm.MIB)

    def test_started_waits_for_qemu_before_the_copy_exists(self):
        # Type=exec: systemd runs "started" before "run" has written the copy (18 December 2026: the copy stayed)
        answers = iter([OSError('no socket yet'), OSError('no socket yet'), 'write', 'running'])
        Path(tcbuildvm.MEMORY_FILE).write_text('{"want": "night"}', encoding='utf-8')   # nobody signed in: no balloon

        def qmp(cmds):
            step = next(answers)
            if isinstance(step, OSError):
                raise step
            if step == 'write':      # meanwhile "run" writes the copy and becomes QEMU
                Path(tcbuildvm.JOIN_RUN_FILE).write_text('{}', encoding='utf-8')
                return [{'return': {'status': 'prelaunch'}}]
            return [{'return': {'status': 'running'}}]
        with mock.patch.object(self.script, 'qmp', qmp), mock.patch.object(self.script.time, 'sleep', lambda s: None), \
                mock.patch('builtins.print'):
            self.assertFalse(os.path.exists(tcbuildvm.JOIN_RUN_FILE))
            self.assertEqual(self.script.cmd_started(), 0)
        self.assertFalse(os.path.exists(tcbuildvm.JOIN_RUN_FILE))


class Rules21December(unittest.TestCase):
    """The owner's rules of 21 December 2026: never on a laptop; never next to Windows (since 23 December 2026; before,
    by choice); on by default on a thin-client-only PC; the PC never powers itself off while it is offered (the monitor
    still goes off); its memory follows sign-in and never goes to swap or zram."""

    def test_never_on_a_laptop(self):
        for chassis in (8, 9, 10, 11, 14, 30, 31, 32):           # a Lenovo V15 reports 10
            state, reason = tcbuildvm.decide(cfg(), ready_facts(chassis=chassis))
            self.assertEqual(state, tcbuildvm.OFF, chassis)
            self.assertIn('laptop', reason)
            self.assertFalse(tcbuildvm.qualifies(cfg(), ready_facts(chassis=chassis, image=None)))
            self.assertFalse(tcbuildvm.wants_partition(cfg(), ready_facts(chassis=chassis, build_part='',
                                                                          free_bytes=100 * GB)))
        for chassis in (0, 2, 3, 4, 6, 7, 13, 35):                # unknown, desktops, towers, all-in-one, mini PC
            self.assertEqual(tcbuildvm.decide(cfg(), ready_facts(chassis=chassis))[0], tcbuildvm.READY, chassis)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'chassis_type')
            self.assertEqual(tcbuildvm.chassis_type(path), 0)
            Path(path).write_text('10\n', encoding='ascii')
            self.assertEqual(tcbuildvm.chassis_type(path), 10)

    def test_never_next_to_windows(self):
        # Owner, 23 December 2026: "its either a lone_TC or a windows client (WC)"; the build VM next to Windows dropped.
        for facts in (ready_facts(desktop=True), ready_facts(desktop=True, desktop_chosen=True)):
            state, reason = tcbuildvm.decide(cfg(), facts)
            self.assertEqual(state, tcbuildvm.OFF)
            self.assertIn('next to Windows', reason)
            self.assertFalse(tcbuildvm.wants_partition(cfg(), dict(facts, build_part='', free_bytes=100 * GB)))
        # a thin-client-only PC needs no choice (on by default)
        self.assertEqual(tcbuildvm.decide(cfg(), ready_facts(desktop=False))[0], tcbuildvm.READY)
        self.assertFalse(hasattr(tcbuildvm, 'DESKTOP_CHOICE'))
        self.assertFalse(hasattr(tcbuildvm, 'desktop_chosen'))

    def test_report_says_laptop_and_choice(self):
        text = tcbuildvm.report(cfg(), ready_facts(chassis=10), tcbuildvm.OFF, 'a laptop', False, False)
        self.assertIn('chassis type: 10 (a laptop: never offered)', text)
        self.assertIn('next to Windows: no', text)
        text = tcbuildvm.report(cfg(), ready_facts(desktop=True), tcbuildvm.OFF, 'next to Windows', True, False)
        self.assertIn('next to Windows: yes (the build VM is never offered there)', text)
        self.assertIn('6400 MB while nobody is', text)

    def test_power_off_never_while_offered(self):
        with tempfile.TemporaryDirectory() as d:
            mark = os.path.join(d, 'buildvm-on')
            proc = os.path.join(d, 'proc')
            os.makedirs(proc)
            self.assertFalse(tcpower.busy(lambda units: False, proc, mark))
            Path(mark).write_text('on\n', encoding='ascii')
            self.assertTrue(tcpower.busy(lambda units: False, proc, mark))
        power = {'screen_off_minutes': 10, 'poweroff_minutes': 60}
        out = tcpower.decide(power, {'signed_in': False, 'idle_seconds': 3 * 3600}, busy=True)
        self.assertEqual(out, {'screen_off': True, 'notice_left': None, 'poweroff': False})   # screen off only

    def test_check_starts_at_boot_before_sign_in(self):
        unit = (UNITS / 'thinclient-buildvm-check.service').read_text(encoding='utf-8')
        self.assertIn('WantedBy=multi-user.target', unit)
        self.assertIn('thinclient-vault.service', unit)             # TC_DATA (the installer's choice) is mounted
        self.assertNotIn('graphical', unit)
        self.assertNotIn('kiosk', unit)

    def test_never_swap_or_zram(self):
        vm = (UNITS / 'thinclient-buildvm.service').read_text(encoding='utf-8')
        self.assertIn('MemorySwapMax=0\n', vm)
        share = tcbuildvm.shares(cfg(), 8192, 4)
        for props in (tcbuildvm.properties(share), tcbuildvm.properties(share, night=True),
                      tcbuildvm.memory_properties(5000)):
            self.assertIn('MemorySwapMax=0', props)

    def test_night_only_when_nobody_is_signed_in_and_no_desks(self):
        self.assertTrue(tcbuildvm.wants_night(False, False))
        for signed_in, desks in ((True, False), (None, False), (False, True)):
            self.assertFalse(tcbuildvm.wants_night(signed_in, desks))

    def test_memory_follows_sign_in(self):
        share = tcbuildvm.shares(cfg(), 8192, 4)
        day, night = share['guest_mb'], share['night_guest_mb']
        step = tcbuildvm.memory_step
        # started while someone was signed in: the balloon took it to its day share; the ceiling follows
        state = {'want': 'day', 'since': 0, 'pending': True}
        state, act = step(state, 60, False, False, day + 10, share, 3)
        self.assertEqual(act, {'max': share['memory_max_mb'], 'balloon': None, 'stop': ''})
        self.assertFalse(state['pending'])
        # nobody signed in: the ceiling goes up first, then the VM may have its night memory
        state, act = step(state, 120, True, False, day, share, 3)
        self.assertEqual(act, {'max': share['night_max_mb'], 'balloon': night, 'stop': ''})
        state, act = step(state, 180, True, True, night, share, 3)
        self.assertEqual(act, {'max': None, 'balloon': None, 'stop': ''})
        # someone signs in while it is idle: the balloon takes it down; the ceiling follows once it got there
        quiet = dict(state)
        state, act = step(quiet, 240, False, False, night, share, 3)
        self.assertEqual(act, {'max': None, 'balloon': day, 'stop': ''})
        state, act = step(state, 300, False, False, day + 500, share, 3)
        self.assertEqual(act['balloon'], day)                    # asked again
        state, act = step(state, 360, False, False, day, share, 3)
        self.assertEqual(act, {'max': share['memory_max_mb'], 'balloon': None, 'stop': ''})
        # ... or it is stopped when it does not give the memory back in time (a build holds it)
        state, act = step(quiet, 240, False, False, night, share, 3)
        state, act = step(state, 240 + 179, False, False, night, share, 3)
        self.assertFalse(act['stop'])
        state, act = step(state, 240 + 180, False, False, night, share, 3)
        self.assertIn('did not give its memory back within 3 min', act['stop'])
        # someone signs in mid-build: stopped at once (the person comes first)
        state, act = step(quiet, 240, False, True, night, share, 3)
        self.assertIn('while the VM was working', act['stop'])
        self.assertIsNone(act['balloon'])

    def test_working_is_the_idle_checks_measure(self):
        self.assertFalse(tcbuildvm.working({}, 60, 10 ** 6))
        self.assertTrue(tcbuildvm.working({'usage_usec': 0, 'at': 0}, 60, 60 * 10 ** 6))
        self.assertFalse(tcbuildvm.working({'usage_usec': 0, 'at': 0}, 60, 6 * 10 ** 6))


class Rules21DecemberScript(unittest.TestCase):
    """The script's side of the rules of 21 December 2026, with the system faked (ScriptFlows' fakes)."""
    setUp = ScriptFlows.setUp
    fake_run = ScriptFlows.fake_run

    def test_facts_next_to_windows_look_at_no_disk(self):
        # Owner, 23 December 2026: never offered next to Windows, so its disk is not looked for (a TC_BUILD an earlier
        # version made there stays as it is).
        tchost = self.script.tchost
        with mock.patch.object(tchost, 'cmdline', lambda: 'boot=live toram tc_route=desktop tc_data=1234-ABCD'), \
                mock.patch.object(self.script.tcown, 'own_disk', lambda: '/dev/should-not-be-used'), \
                mock.patch.object(self.script, 'too_small', lambda: ''), \
                mock.patch.object(tcbuildvm, 'chassis_type', lambda: 3):
            found = self.script.facts(cfg())
        self.assertEqual((found['disk'], found['desktop'], found['chassis']), ('', True, 3))
        self.assertNotIn('desktop_chosen', found)
        self.assertEqual(tcbuildvm.decide(cfg(), dict(found, selected=True))[0], tcbuildvm.OFF)

    def test_check_marks_the_pc_to_stay_on_only_while_offered(self):
        mark = os.path.join(self.d, 'buildvm-on')
        with mock.patch.object(tcpower, 'BUILDVM_ON_FILE', mark), \
                mock.patch.object(self.script, 'run', self.fake_run()), mock.patch('builtins.print'):
            with mock.patch.object(self.script, 'decision', lambda: (cfg(), ready_facts(), tcbuildvm.READY, 'ok')):
                self.script.cmd_check()
            self.assertTrue(os.path.exists(mark))
            # only its system still to come: offered all the same
            facts = ready_facts(image=None)
            with mock.patch.object(self.script, 'decision', lambda: (cfg(), facts, tcbuildvm.REFUSED, 'x')):
                self.script.cmd_check()
            self.assertTrue(os.path.exists(mark))
            with mock.patch.object(self.script, 'decision', lambda: (cfg(), ready_facts(chassis=10), tcbuildvm.OFF,
                                                                     'a laptop')):
                self.script.cmd_check()
            self.assertFalse(os.path.exists(mark))
            with mock.patch.object(self.script, 'decision', lambda: (cfg(enabled=False), {}, tcbuildvm.OFF, 'off')):
                self.script.cmd_check()
            self.assertFalse(os.path.exists(mark))

    def follow(self, night, busy_usage, actual_mb, state=None, now=1000):
        if state is not None:
            Path(tcbuildvm.MEMORY_FILE).write_text(json.dumps(state), encoding='utf-8')
        sent = []

        def qmp(cmds):
            sent.extend(cmds)
            if cmds == ['query-balloon']:
                return [{'return': {'actual': actual_mb * tcbuildvm.MIB}}]
            return [{'return': {}}]
        self.calls = []
        idle = {'usage_usec': 0, 'at': now - 60}
        with mock.patch.object(self.script, 'qmp', qmp), mock.patch.object(self.script, 'night_now', lambda: night), \
                mock.patch.object(tcbuildvm, 'memory_mb', lambda: 8192), \
                mock.patch.object(tcbuildvm, 'threads', lambda: 4), \
                mock.patch.object(self.script, 'run', self.fake_run()), mock.patch('builtins.print'):
            stopped = self.script.follow_signin(cfg(), idle, now, busy_usage)
        balloons = [c['arguments']['value'] // tcbuildvm.MIB for c in sent if isinstance(c, dict)]
        return stopped, balloons

    def test_memory_follows_sign_in_in_the_idle_round(self):
        share = tcbuildvm.shares(cfg(), 8192, 4)
        # nobody signed in: the ceiling up first, then the balloon
        stopped, balloons = self.follow(True, 0, share['guest_mb'], {'want': 'day', 'since': 0, 'pending': False})
        self.assertFalse(stopped)
        self.assertEqual(balloons, [share['night_guest_mb']])
        sets = [c for c in self.calls if c[:2] == ['systemctl', 'set-property']]
        self.assertEqual(sets, [['systemctl', 'set-property', '--runtime', tcbuildvm.UNIT,
                                 f"MemoryMax={share['night_max_mb']}M", 'MemorySwapMax=0']])
        # someone signs in mid-build: stopped
        stopped, balloons = self.follow(False, 50 * 10 ** 6, share['night_guest_mb'])
        self.assertTrue(stopped)
        self.assertIn(['systemctl', 'stop', '--no-block', tcbuildvm.UNIT], self.calls)
        # someone signs in while it is quiet: given back, then the ceiling follows
        Path(tcbuildvm.MEMORY_FILE).write_text(json.dumps({'want': 'night', 'since': 0, 'pending': False}),
                                               encoding='utf-8')
        stopped, balloons = self.follow(False, 10 ** 6, share['night_guest_mb'])
        self.assertEqual((stopped, balloons), (False, [share['guest_mb']]))
        stopped, balloons = self.follow(False, 10 ** 6, share['guest_mb'], now=1060)
        self.assertEqual(balloons, [])
        self.assertIn(['systemctl', 'set-property', '--runtime', tcbuildvm.UNIT,
                       f"MemoryMax={share['memory_max_mb']}M", 'MemorySwapMax=0'], self.calls)


class WindowsInstallerBuildVm(unittest.TestCase):
    """The Windows installer no longer asks for the build machine (owner, 23 December 2026; its question was agreed on 22
    December 2026 and is kept at the tag archive/tc-next-to-windows-20261223); the removal still deletes a TC_BUILD an
    earlier version left room for."""

    def setUp(self):
        self.install = (MODULE / 'windows/install-thinclient.ps1').read_text(encoding='utf-8')
        self.uninstall = (MODULE / 'windows/uninstall-thinclient.ps1').read_text(encoding='utf-8')

    def test_no_question_and_no_room(self):
        for gone in ('can also be a build machine', '$buildAskText', 'Ask-BuildVm', 'Shrink-ForBuildVm', 'Write-BuildVmChoice',
                     'Test-Laptop', '$BuildVm', "'build-vm'", 'build_offset ='):
            self.assertNotIn(gone, self.install)

    def test_the_removal_deletes_tc_build(self):
        self.assertIn('$s.build_offset', self.uninstall)
        self.assertIn("removing the build VM's disk (TC_BUILD)", self.uninstall)
        self.assertLess(self.uninstall.index('TC_BUILD'), self.uninstall.index("Say 'Growing C: back'"))


if __name__ == '__main__':
    unittest.main()
