"""The open room and Guest's locked boxes (item 203; design: docs/guides/thin-client-personal.md, section 9; the
box-key contract, version 4). Which device gets a room and where it goes (an 8 GB-layout stick never, next to
Windows never, the build VM's and the desks' space first), Guest's share and first come first served, the boxes' life
with a faked cryptsetup (made whole, never overwritten, `new: false` without a file makes one, the key only through a
pipe), which boxes go and when (only on the server's word and in the server's time), the contract's texts and its seal
(HKDF against RFC 5869, X25519 against RFC 7748 in the stand-in, the tag checked first), open_box and start_fresh
against the test stand-in, the "no box without a vault" rule, and the image's wiring. The image's own modules are
imported for real; disks and the server are faked. Tests marked Linux-only use openssl through pipes.

Written with AI assistance (Claude Code)."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
UNITS = RFS / 'etc/systemd/system'
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(MODULE / 'testing'))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import guest_box_standin as standin  # noqa: E402
import tcguest  # noqa: E402
import tcroom  # noqa: E402

MIB = 1048576
BOX_A, BOX_B, BOX_C = 'a' * 32, 'b' * 32, 'c' * 32
DAY = 86400
LINUX = os.path.exists('/dev/stdin') and shutil.which('openssl') is not None and os.name == 'posix'


class FakeSystem:
    """cryptsetup, mkfs, mount: recorded; a box's key is remembered at luksFormat and checked at open."""

    def __init__(self, fsck=0):
        self.calls, self.keys, self.mapped, self.mounted, self.fsck = [], {}, set(), set(), fsck

    def run(self, command, data=None, timeout=300):
        self.calls.append((command, data))
        tool = command[0]
        if tool == 'fallocate':
            size = int(command[2].rstrip('MiB')) * MIB
            with open(command[3], 'wb') as handle:
                handle.truncate(size)
        elif tool == 'cryptsetup' and command[1] == 'luksFormat':
            self.keys[self.box(command[-1])] = data
        elif tool == 'cryptsetup' and command[1] == 'open':
            path, name = command[-2], command[-1]
            if self.keys.get(self.box(path)) != data:
                return 2, '', 'No key available with this passphrase.'
            self.mapped.add(name)
        elif tool == 'cryptsetup' and command[1] == 'close':
            self.mapped.discard(command[-1])
        elif tool == 'cryptsetup' and command[1] == 'erase':
            self.keys.pop(self.box(command[-1]), None)
        elif tool == 'e2fsck':
            return self.fsck, '', ''
        elif tool == 'mount':
            self.mounted.add(command[-1])
        elif tool == 'umount':
            self.mounted.discard(command[-1])
        return 0, '', ''

    @staticmethod
    def box(path):
        """The box a file belongs to (a new box's file is renamed into place when made)."""
        return os.path.basename(path).split('.')[0]

    def ok(self, command, data=None, timeout=300):
        return self.run(command, data, timeout)[0] == 0

    def exists(self, path):
        return path.startswith('/dev/mapper/') and path[len('/dev/mapper/'):] in self.mapped

    def ismount(self, path):
        return path in self.mounted

    def tools(self):
        return [c[0][:2] for c in self.calls]


class Place(unittest.TestCase):
    """Which device gets a room, and where it goes."""

    def test_an_8_gb_layout_stick_never_gets_a_room(self):
        allowed, why = tcroom.may_have_room('stick', True, 64)
        self.assertFalse(allowed)
        self.assertIn('8 GB layout', why)
        self.assertEqual(tcroom.may_have_room('stick', True, 512), (True, ''), 'the new layout: TC_DATA 512 MB')
        self.assertEqual(tcroom.may_have_room('stick', False, 64), (True, ''), 'an erase-installed disk of today')

    def test_never_next_to_windows_never_a_desk_never_the_menus_tools_never_an_mbr_disk(self):
        self.assertFalse(tcroom.may_have_room('desktop', False, 4096, others=1)[0])
        self.assertTrue(tcroom.may_have_room('desktop', False, 4096, others=0)[0], 'an office desktop alone on its PC')
        self.assertFalse(tcroom.may_have_room('stick', True, 512, desk=True)[0])
        self.assertFalse(tcroom.may_have_room('stick', True, 512, mode=True)[0])
        self.assertFalse(tcroom.may_have_room('stick', True, 512, gpt=False)[0])
        self.assertFalse(tcroom.may_have_room('', True, 512)[0])

    def test_a_16_gb_stick_gets_about_6_gb_and_guest_5_gb_so_at_least_10_people(self):
        image_mb = 8715                                       # build_stick.sh's layout (make-stick's total_mb(1792))
        stick_sectors = 15500000000 // 512                    # a stick sold as 16 GB
        gap = tcroom.last_gap((34, stick_sectors - 34), [(2048, image_mb * 2048 - 1)])
        first, last = tcroom.plan_room(gap)
        room_mb = (last - first + 1) * 512 // MIB
        self.assertGreater(room_mb, 5900)
        share = tcroom.guest_share_mb(room_mb)
        self.assertGreaterEqual(share // tcroom.box_mb('stick'), 10)

    def test_the_room_starts_on_a_mib_boundary_after_the_last_partition_and_fills_the_rest(self):
        gap = tcroom.last_gap((34, 4000000), [(2048, 409599), (409600, 1000000)])
        self.assertEqual(gap[0], 489 * MIB)
        first, last = tcroom.plan_room(gap)
        self.assertEqual(first * 512 % MIB, 0)
        self.assertLessEqual((last + 1) * 512, (4000000 + 1) * 512)

    def test_too_little_space_gives_no_room(self):
        self.assertIsNone(tcroom.plan_room((0, 1000 * MIB)))
        self.assertIsNone(tcroom.plan_room(None))

    def test_on_a_pcs_own_disk_the_build_vm_and_the_desks_come_first(self):
        gap_mb = 200000
        reserve = tcroom.disk_reserve_mb('disk', gap_mb)
        self.assertEqual(reserve, tcroom.DESKS_MB + 60 * 1000 ** 3 // MIB + 1 + 8)
        self.assertEqual(tcroom.disk_reserve_mb('stick', gap_mb), 0, 'a stick keeps nothing for them')
        self.assertEqual(tcroom.disk_reserve_mb('disk', gap_mb, has_build=True, has_desks=True), 0, 'already made')
        self.assertEqual(tcroom.disk_reserve_mb('disk', gap_mb, builds_on=False, desks_on=False), 0)
        self.assertEqual(tcroom.disk_reserve_mb('disk', gap_mb, can_build=False), tcroom.DESKS_MB, 'a laptop')
        self.assertEqual(tcroom.disk_reserve_mb('disk', 30000), tcroom.DESKS_MB, 'a disk the build VM never fits')
        first, _last = tcroom.plan_room((0, gap_mb * MIB), reserve)
        self.assertEqual(first * 512 // MIB, reserve, 'the room after the space kept for them')

    def test_the_table_is_read_from_the_disk_itself(self):
        import struct
        import zlib
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'disk.img')
            entries = bytearray(128 * 128)
            for i, (first, last, name) in enumerate(((2048, 4095, 'TC_EFI'), (4096, 8191, 'TC_DATA'))):
                entry = bytearray(128)
                entry[0:16] = b'\x01' * 16
                entry[16:32] = bytes([i + 1]) * 16
                struct.pack_into('<QQ', entry, 32, first, last)
                entry[56:56 + len(name) * 2] = name.encode('utf-16-le')
                entries[i * 128:(i + 1) * 128] = entry
            head = bytearray(512)
            head[0:8] = b'EFI PART'
            struct.pack_into('<IIIIQQQQ', head, 8, 0x10000, 92, 0, 0, 1, 20479, 34, 20446)
            struct.pack_into('<QII', head, 72, 2, 128, 128)
            struct.pack_into('<I', head, 88, zlib.crc32(bytes(entries)) & 0xffffffff)
            struct.pack_into('<I', head, 16, zlib.crc32(bytes(head[:92])) & 0xffffffff)
            with open(path, 'wb') as handle:
                handle.truncate(20480 * 512)
                handle.seek(512)
                handle.write(head)
                handle.write(entries)
            table = tcroom.read_table(path)
        self.assertEqual(table['usable'], (34, 20446))
        self.assertEqual(table['names'], {'TC_EFI': 1, 'TC_DATA': 2})
        self.assertEqual(table['backup'], 20479)
        self.assertEqual(tcroom.last_gap(table['usable'], table['used']), (8192 * 512, 20447 * 512 // MIB * MIB))


class Share(unittest.TestCase):
    def test_box_sizes_per_medium_the_servers_space_within_limits_never_over_the_share(self):
        self.assertEqual(tcroom.box_mb('stick'), 500)
        self.assertEqual(tcroom.box_mb('disk'), 5120)
        self.assertEqual(tcroom.box_mb('stick', 800), 800)
        self.assertEqual(tcroom.box_mb('stick', 10), 500, 'under the floor: the medium\'s size')
        self.assertEqual(tcroom.box_mb('stick', True), 500)
        self.assertEqual(tcroom.box_mb('disk', share_mb=3000), 3000)
        self.assertEqual(tcroom.guest_share_mb(6000), 4976)
        self.assertEqual(tcroom.guest_share_mb(500), 0)

    def test_no_box_without_a_vault(self):
        with tempfile.TemporaryDirectory() as run:
            self.assertFalse(tcroom.box_allowed(run)[0], 'no vault-status: "none"')
            for word, allowed in (('open', True), ('none', False), ('locked', False), ('weak', False)):
                Path(run, 'vault-status').write_text(word + '\n', encoding='utf-8')
                self.assertEqual(tcroom.box_allowed(run)[0], allowed, word)


def answer(delete=(), unknown=(), now=1000 * DAY, days=90):
    return {'ok': True, 'delete': list(delete), 'unknown': list(unknown), 'days': days, 'now': now}


class WhichGo(unittest.TestCase):
    """Contract sections 5 and 6, counted only in the server's time."""

    def test_only_a_good_answer_counts(self):
        self.assertTrue(tcroom.answer_ok(answer()))
        for bad in (None, {}, {'ok': False, 'code': 'clock', 'now': 5}, dict(answer(), now=None),
                    dict(answer(), delete=None), dict(answer(), unknown=['x']), dict(answer(), ok='yes')):
            self.assertFalse(tcroom.answer_ok(bad), bad)
            self.assertEqual(tcroom.to_delete({BOX_A: {'mb': 500, 'used': 1}}, bad), [])

    def test_delete_now_unknown_only_after_its_days_in_server_time_never_the_open_one(self):
        now = 1000 * DAY
        boxes = {BOX_A: {'mb': 500, 'used': now - 5 * DAY}, BOX_B: {'mb': 500, 'used': now - 91 * DAY},
                 BOX_C: {'mb': 500, 'used': None}}
        self.assertEqual(tcroom.to_delete(boxes, answer(delete=[BOX_A], unknown=[BOX_B, BOX_C], now=now)),
                         [BOX_A, BOX_B], 'C has no server time yet: never for its days')
        self.assertEqual(tcroom.to_delete(boxes, answer(delete=[BOX_A], unknown=[BOX_B], now=now), BOX_A), [BOX_B])
        self.assertEqual(tcroom.to_delete(boxes, answer(unknown=[BOX_B], now=now, days=120)), [])
        self.assertEqual(tcroom.to_delete(boxes, answer(now=now)), [], 'in neither list: kept')

    def test_the_first_day_unknown_is_kept_and_a_break_starts_it_again(self):
        since = tcroom.update_unknown({}, answer(unknown=[BOX_A], now=100))
        since = tcroom.update_unknown(since, answer(unknown=[BOX_A, BOX_B], now=200))
        self.assertEqual(since, {BOX_A: 100, BOX_B: 200})
        since = tcroom.update_unknown(since, answer(unknown=[BOX_B], now=300))
        since = tcroom.update_unknown(since, answer(unknown=[BOX_A, BOX_B], now=400))
        self.assertEqual(since, {BOX_A: 400, BOX_B: 200})

    def test_last_use_takes_the_servers_now_of_the_next_good_answer(self):
        uses = {BOX_A: {'used': 50, 'pending': True}, BOX_B: {'used': 60, 'pending': False}, 'gone' * 8: {'used': 1}}
        got = tcroom.update_used(uses, {BOX_A: {}, BOX_B: {}, BOX_C: {}}, answer(now=500))
        self.assertEqual(got, {BOX_A: {'used': 500, 'pending': False}, BOX_B: {'used': 60, 'pending': False},
                               BOX_C: {'used': None, 'pending': False}})

    def test_a_full_room_gives_back_deleted_then_unknown_for_30_days_oldest_first_only_as_needed(self):
        now = 1000 * DAY
        boxes = {BOX_A: {'mb': 500, 'used': now - 50 * DAY}, BOX_B: {'mb': 500, 'used': now - 80 * DAY},
                 BOX_C: {'mb': 500, 'used': now - 70 * DAY}}
        since = {BOX_B: now - 31 * DAY, BOX_C: now - 40 * DAY, BOX_A: now - 5 * DAY}
        good = answer(unknown=[BOX_A, BOX_B, BOX_C], now=now)
        self.assertEqual(tcroom.to_free(boxes, good, since, 500, 100), [BOX_B], 'the one unused longest')
        self.assertEqual(tcroom.to_free(boxes, good, since, 1000, 100), [BOX_B, BOX_C])
        self.assertIsNone(tcroom.to_free(boxes, good, since, 2000, 100), 'A is unknown for 5 days only')
        self.assertEqual(tcroom.to_free(boxes, answer(delete=[BOX_A], now=now), since, 500, 100), [BOX_A])
        self.assertIsNone(tcroom.to_free(boxes, None, since, 500, 100), 'no answer: nothing goes, free = 0')
        self.assertEqual(tcroom.to_free(boxes, None, since, 500, 600), [], 'room enough: nothing goes')
        self.assertIsNone(tcroom.to_free(boxes, answer(delete=[BOX_A], now=now), since, 500, 100, open_box=BOX_A))

    def test_the_report_and_its_signed_text(self):
        text = tcroom.report_text({BOX_B: {'mb': 500, 'used': None}, BOX_A: {'mb': 120, 'used': 77}})
        self.assertEqual(text, '[{"box":"%s","mb":120,"used":77},{"box":"%s","mb":500,"used":0}]' % (BOX_A, BOX_B))
        signed = tcroom.boxes_signed_text('https://erp.example.com', 'office-7', 'f' * 32, 123, text)
        self.assertEqual(signed.decode().split('\n'), ['tc-guest-boxes-v2', 'https://erp.example.com', 'office-7',
                                                       'f' * 32, '123', hashlib.sha256(text.encode()).hexdigest()])
        self.assertFalse(signed.endswith(b'\n'))


class Boxes(unittest.TestCase):
    """The boxes' life in a room folder, with cryptsetup faked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.mount, self.run_dir, self.tc_run = (os.path.join(self.tmp.name, n) for n in ('room', 'state', 'tc'))
        for folder in (self.mount, self.run_dir, self.tc_run):
            os.makedirs(folder)
        os.makedirs(os.path.join(self.mount, 'guest'))
        Path(self.mount, 'room.json').write_text(json.dumps({'room': 'e' * 32}), encoding='utf-8')
        Path(self.tc_run, 'vault-status').write_text('open\n', encoding='utf-8')
        self.system = FakeSystem()
        self.clock = [1000.0]
        self.room = tcroom.Room(self.mount, self.run_dir, self.system, clock=lambda: self.clock[0], room_mb=2048)
        self.home = os.path.join(self.tmp.name, 'home')
        os.makedirs(self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def open_for(self, box=BOX_A, key=b'k' * 32, new=True, space=None):
        asked = []

        def ask(free):
            asked.append(free)
            return {'box': box, 'key': key, 'new': new, 'space_mb': space}
        got = tcroom.open_for(self.room, self.home, 0, 0, ask, self.tc_run)
        return got, asked

    def test_a_new_box_is_made_whole_with_the_key_only_on_a_pipe_then_opened_and_closed(self):
        got, asked = self.open_for()
        self.assertEqual(got, {'keep': True, 'box': BOX_A, 'why': ''})
        self.assertEqual(asked, [True])
        self.assertEqual(os.path.getsize(self.room.path(BOX_A)), 500 * MIB)
        self.assertFalse(os.path.exists(self.room.path(BOX_A, '.new')))
        for command, data in self.system.calls:
            self.assertNotIn(b'k' * 32, b' '.join(c.encode() for c in command), 'never on a command line')
            if command[:2] in (['cryptsetup', 'luksFormat'], ['cryptsetup', 'open']):
                self.assertEqual(data, b'k' * 32)
                self.assertIn('-', command)
        fmt = next(c for c, _d in self.system.calls if c[:2] == ['cryptsetup', 'luksFormat'])
        self.assertIn('pbkdf2', fmt)
        self.assertIn('luks2', fmt)
        self.assertEqual(self.room.open_box(), BOX_A)
        self.assertEqual(self.open_for(BOX_B)[0]['keep'], False, 'one box open at a time')
        self.assertEqual(tcroom.close_for(self.room, self.home), BOX_A)
        self.assertEqual(self.room.open_box(), '')
        self.assertNotIn('tcbox-' + BOX_A, self.system.mapped)
        self.assertTrue(self.room.uses()[BOX_A]['pending'], 'its use waits for the server\'s time')

    def test_new_true_never_overwrites_a_file_new_false_without_a_file_makes_one(self):
        self.open_for(new=False)
        tcroom.close_for(self.room, self.home)
        calls = len(self.system.calls)
        got, _ = self.open_for(new=True)
        self.assertFalse(got['keep'])
        self.assertIn('never overwritten', got['why'])
        self.assertFalse([c for c, _d in self.system.calls[calls:] if c[:2] == ['cryptsetup', 'luksFormat']])
        got, _ = self.open_for(new=False)
        self.assertTrue(got['keep'], 'the same box opens again with its key')

    def test_a_wrong_key_or_a_broken_file_system_keeps_nothing_and_deletes_nothing(self):
        self.open_for()
        tcroom.close_for(self.room, self.home)
        got, _ = self.open_for(key=b'x' * 32, new=False)
        self.assertFalse(got['keep'])
        self.assertTrue(os.path.exists(self.room.path(BOX_A)))
        self.system.fsck = 4
        got, _ = self.open_for(new=False)
        self.assertFalse(got['keep'])
        self.assertTrue(os.path.exists(self.room.path(BOX_A)))
        self.assertNotIn('tcbox-' + BOX_A, self.system.mapped)

    def test_no_key_no_vault_no_room_keeps_nothing(self):
        self.assertFalse(tcroom.open_for(self.room, self.home, 0, 0, lambda free: {'keep': False, 'reason': 'off'},
                                         self.tc_run)['keep'])
        self.assertFalse(tcroom.open_for(self.room, self.home, 0, 0, lambda free: None, self.tc_run)['keep'])
        Path(self.tc_run, 'vault-status').write_text('none\n', encoding='utf-8')
        got, asked = self.open_for()
        self.assertFalse(got['keep'])
        self.assertEqual(asked, [], 'no vault: the server is not even asked')
        self.assertIn('vault', got['why'])

    def test_first_come_first_served_and_nobodys_box_is_deleted_for_a_newcomer(self):
        # Guest's share: 2048 - 1024 = 1024 MB: two boxes of 500 MB
        for box in (BOX_A, BOX_B):
            self.assertTrue(self.open_for(box)[0]['keep'])
            tcroom.close_for(self.room, self.home)
        got, asked = self.open_for(BOX_C)
        self.assertFalse(got['keep'])
        self.assertEqual(asked, [False], 'free = 0 when nothing could be given back')
        self.assertEqual(set(self.room.boxes()), {BOX_A, BOX_B})

    def test_a_full_room_gives_back_what_the_server_deleted_but_only_after_new_true(self):
        for box in (BOX_A, BOX_B):
            self.open_for(box)
            tcroom.close_for(self.room, self.home)
        self.room.take_answer(answer(unknown=[BOX_B], now=500 * DAY))   # B unknown from now; nothing deleted
        self.assertEqual(set(self.room.boxes()), {BOX_A, BOX_B})
        self.assertEqual(self.room.boxes()[BOX_A]['used'], 500 * DAY, 'last use in the server\'s time')
        self.room.take_answer(answer(unknown=[BOX_B], now=531 * DAY))
        self.assertEqual(set(self.room.boxes()), {BOX_A, BOX_B}, 'unknown, used 31 days ago: kept (90 days)')
        got, asked = self.open_for(BOX_C, new=False)
        self.assertEqual(asked, [True], 'free: B has been unknown for 31 days')
        self.assertTrue(got['keep'])
        self.assertEqual(set(self.room.boxes()), {BOX_A, BOX_C})

    def test_said_no_room_then_a_key_after_a_lost_answer_writes_nothing_and_drops_the_key(self):
        for box in (BOX_A, BOX_B):
            self.open_for(box)
            tcroom.close_for(self.room, self.home)
        # the room is full and no box may go: the request says `free` = 0. The server's first answer was lost; the
        # very same request brings a key for a box this PC has no file of (`new: false`).
        sent, got = [], {}

        def ask(free):
            sent.append(free)
            got.update({'box': BOX_C, 'key': b'k' * 32, 'new': False, 'space_mb': None})
            return got
        calls = len(self.system.calls)
        files = sorted(os.listdir(os.path.join(self.mount, 'guest')))
        result = tcroom.open_for(self.room, self.home, 0, 0, ask, self.tc_run)
        self.assertEqual(sent, [False])
        self.assertFalse(result['keep'])
        self.assertIn('said no room', result['why'])
        self.assertEqual(sorted(os.listdir(os.path.join(self.mount, 'guest'))), files, 'nothing written')
        self.assertEqual(self.system.calls[calls:], [], 'no fallocate, no cryptsetup, nothing deleted')
        self.assertEqual(set(self.room.boxes()), {BOX_A, BOX_B})
        self.assertNotIn('key', got, 'the key is dropped')
        self.assertEqual(self.room.open_box(), '')

    def test_said_room_and_new_false_without_a_file_makes_one(self):
        result, asked = self.open_for(BOX_C, new=False)
        self.assertEqual(asked, [True])
        self.assertTrue(result['keep'])
        self.assertTrue(os.path.exists(self.room.path(BOX_C)))

    def test_a_full_room_without_a_fresh_answer_asks_boxes_first(self):
        for box in (BOX_A, BOX_B):
            self.open_for(box)
            tcroom.close_for(self.room, self.home)
        asked = []

        def refresh():
            asked.append(1)
            self.room.take_answer(answer(unknown=[], now=600 * DAY))
            self.room.take_answer(answer(unknown=[], now=601 * DAY))
        got = tcroom.open_for(self.room, self.home, 0, 0, lambda free: {'box': BOX_C, 'key': b'k' * 32, 'new': True,
                                                                        'space_mb': None}, self.tc_run, refresh)
        self.assertEqual(asked, [1])
        self.assertFalse(got['keep'], 'both boxes alive: nobody\'s box goes for a newcomer')
        self.assertEqual(set(self.room.boxes()), {BOX_A, BOX_B})
        tcroom.open_for(self.room, self.home, 0, 0, lambda free: None, self.tc_run, refresh)
        self.assertEqual(asked, [1], 'an answer at most an hour old will do')

    def test_an_answer_older_than_an_hour_frees_nothing(self):
        for box in (BOX_A, BOX_B):
            self.open_for(box)
            tcroom.close_for(self.room, self.home)
        self.room.take_answer(answer(now=500 * DAY))
        self.room.take_answer(dict(answer(now=600 * DAY), unknown=[]))
        self.clock[0] += 3601
        self.assertFalse(self.room.could_have(500))

    def test_the_servers_delete_goes_at_once_an_open_box_when_it_closes(self):
        self.open_for(BOX_A)
        gone = self.room.take_answer(answer(delete=[BOX_A], now=10 * DAY))
        self.assertEqual(gone, [], 'open: left for the next answer')
        tcroom.close_for(self.room, self.home)
        self.assertEqual(self.room.take_answer(answer(delete=[BOX_A], now=11 * DAY)), [BOX_A])
        self.assertFalse(os.path.exists(self.room.path(BOX_A)))
        erase = [c for c, _d in self.system.calls if c[:2] == ['cryptsetup', 'erase']]
        self.assertTrue(erase, 'the header is erased before the file goes')

    def test_unfinished_boxes_go_at_the_start_finished_ones_never(self):
        Path(self.room.path(BOX_A, '.new')).write_bytes(b'x')
        Path(self.room.path(BOX_B)).write_bytes(b'x')
        self.assertEqual(self.room.clean_unfinished(), [BOX_A + '.new'])
        self.assertTrue(os.path.exists(self.room.path(BOX_B)))

    def test_the_room_belongs_to_one_server(self):
        self.assertFalse(self.room.belongs_to('http://erp.example.com'))
        self.assertTrue(self.room.belongs_to('https://erp.example.com'))
        self.assertTrue(self.room.belongs_to('https://erp.example.com'))
        self.assertFalse(self.room.belongs_to('https://test.example.com'), 'pointed at the test site: no')
        self.assertEqual(self.room.info()['room'], 'e' * 32)


class Seal(unittest.TestCase):
    """Section 3's crypto: HKDF (RFC 5869), X25519 (RFC 7748, in the stand-in), the tag checked first."""

    def test_hkdf_rfc_5869_case_1(self):
        okm = tcguest.hkdf(bytes.fromhex('0b' * 22), bytes.fromhex('000102030405060708090a0b0c'),
                           bytes.fromhex('f0f1f2f3f4f5f6f7f8f9'), 42)
        self.assertEqual(okm.hex(), '3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf'
                                    '34007208d5b887185865')

    def test_x25519_rfc_7748(self):
        scalar = bytes.fromhex('a546e36bf0527c9d3b16154b82465edd62144c0ac1fc5a18506a2244ba449ac4')
        u = bytes.fromhex('e6db6867583030db3594c1a424b15f7c726624ec26b3353b10a903a6d0ab1c4c')
        self.assertEqual(standin.x25519(scalar, u).hex(),
                         'c3da55379de9c6908e94ea4df28d084f32eccf03491c71f754b4075577a28552')
        alice = bytes.fromhex('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a')
        self.assertEqual(standin.public(alice).hex(),
                         '8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a')

    def sealed(self, new=True, space=500):
        private = os.urandom(32)
        seal_hex = standin.public(private).hex()
        key = os.urandom(32)
        sealed = standin.seal(seal_hex, '1' * 32, 'office-7', 'e' * 32, BOX_A, new, space, key)
        shared = standin.x25519(private, bytes.fromhex(sealed['key']))
        return shared, seal_hex, {'box': BOX_A, 'new': new, 'space_mb': space, 'sealed': sealed}, key

    def test_the_key_comes_out_only_with_a_matching_tag(self):
        shared, seal_hex, got, key = self.sealed()
        self.assertEqual(tcguest.unseal(shared, seal_hex, got, '1' * 32, 'office-7', 'e' * 32), key)
        for change in ({'new': False}, {'space_mb': 501}, {'box': BOX_B}):
            with self.assertRaises(tcguest.Failed):
                tcguest.unseal(shared, seal_hex, dict(got, **change), '1' * 32, 'office-7', 'e' * 32)
        for wrong in (('2' * 32, 'office-7', 'e' * 32), ('1' * 32, 'office-8', 'e' * 32),
                      ('1' * 32, 'office-7', 'f' * 32)):
            with self.assertRaises(tcguest.Failed):
                tcguest.unseal(shared, seal_hex, got, *wrong)

    def test_the_signed_texts_line_by_line(self):
        ticket = 'v1.' + '1' * 32 + '.' + 's' * 30
        text = tcguest.open_text('https://erp.example.com', 'office-7', '1' * 32, 'e' * 32, 'stick', True, 'vault',
                                 '5' * 64, ticket).decode()
        self.assertEqual(text.split('\n'), ['tc-guest-open-v2', 'https://erp.example.com', 'office-7', '1' * 32,
                                            'e' * 32, 'stick', '1', 'vault', '5' * 64,
                                            hashlib.sha256(ticket.encode()).hexdigest()])
        fresh = tcguest.fresh_text('https://erp.example.com', 'office-7', '1' * 32, 'e' * 32, ticket).decode()
        self.assertEqual(fresh.split('\n')[0], 'tc-guest-fresh-v2')
        self.assertEqual(len(fresh.split('\n')), 6)
        self.assertEqual(tcguest.answer_text('1' * 32, 'd', 'e' * 32, BOX_A, False, 500).decode().split('\n'),
                         ['tc-guest-answer-v2', '1' * 32, 'd', 'e' * 32, BOX_A, '0', '500'])

    def test_how_the_session_key_is_kept(self):
        here = [('/', 'squashfs'), ('/run', 'tmpfs'), ('/run/thinclient-data', 'ext4'),
                ('/run/thinclient-vault', 'ext4')]
        tpm, vault = '/run/thinclient/tpm', '/run/thinclient-vault'
        self.assertEqual(tcguest.kept_word('/run/thinclient/tpm/session-key.pem', tpm, vault, here), 'tpm')
        self.assertEqual(tcguest.kept_word('/run/thinclient-vault/tailscale/session-key.pem', tpm, vault, here),
                         'vault')
        self.assertEqual(tcguest.kept_word('/run/thinclient-data/tailscale/session-key.pem', tpm, vault, here),
                         'clear', 'on TC_DATA: written in the clear, though under /run')
        self.assertEqual(tcguest.kept_word('/run/thinclient/session-key.pem', tpm, vault, here), 'memory')
        self.assertEqual(tcguest.kept_word('/run/thinclient/session-key.pem', tpm, vault, []), 'clear', 'not known')
        self.assertEqual(tcguest.kept_word('', tpm, vault, here), 'clear')
        self.assertEqual(tcguest.worse('tpm', 'vault'), 'vault')
        self.assertEqual(tcguest.worse('memory', 'clear'), 'clear')
        self.assertEqual(tcguest.worse('tpm', 'nonsense'), 'clear')


class Calls(unittest.TestCase):
    """open_box and start_fresh against the test stand-in (the seal made in plain Python where openssl cannot take
    keys through pipes)."""

    TICKET = 'v1.' + '1' * 32 + '.' + 's' * 30

    def setUp(self):
        self.server = standin.StandIn()
        self.private = os.urandom(32)
        self._new, self._shared = tcguest.new_seal, tcguest.shared_secret
        if not LINUX:
            tcguest.new_seal = lambda: (self.private, standin.public(self.private).hex())
            tcguest.shared_secret = lambda private, peer: standin.x25519(private, bytes.fromhex(peer))

    def tearDown(self):
        tcguest.new_seal, tcguest.shared_secret = self._new, self._shared

    def sign(self, data):
        self.signed = data
        return {'key': '7' * 64, 'signature': '8' * 128}

    def ask(self, send=None, free=True, kept='vault'):
        return tcguest.open_box('https://erp.example.com', self.TICKET, '1' * 32, 'office-7', 'e' * 32, 'stick', free,
                                kept, self.sign, send or self.server.send)

    def test_a_key_the_first_time_the_same_box_and_key_the_next(self):
        first = self.ask()
        self.assertEqual((len(first['key']), first['new'], first['space_mb']), (32, True, 500))
        name, body = self.server.calls[0]
        self.assertEqual(name, 'open_box')
        self.assertEqual(set(body), {'ticket', 'device', 'room', 'medium', 'free', 'kept', 'seal', 'key', 'signature'})
        self.assertEqual(self.signed.decode().split('\n')[0], 'tc-guest-open-v2')
        self.assertNotIn(first['key'].hex(), json.dumps(self.server.calls))
        again = self.ask()
        self.assertEqual((again['box'], again['key'], again['new']), (first['box'], first['key'], False))

    def test_every_reason_keeps_nothing(self):
        for reason in tcguest.REASONS:
            got = self.ask(standin.StandIn(keep=False, reason=reason).send)
            self.assertEqual(got, {'keep': False, 'reason': reason})
        self.assertEqual(self.ask(kept='clear')['reason'], 'key_in_clear')
        self.assertEqual(self.ask(free=False)['reason'], 'no_room')
        self.assertEqual(self.ask(lambda o, n, b: {'ok': False, 'code': 'too_late'})['reason'], 'refused:too_late')
        self.assertEqual(tcguest.NOTHING_SAVED, 'Nothing is saved on this PC.')

    def test_no_answer_sends_the_very_same_request_once_more(self):
        bodies = []

        def send(origin, name, body):
            bodies.append(body)
            return None if len(bodies) == 1 else self.server.send(origin, name, body)
        got = self.ask(send)
        self.assertEqual(len(bodies), 2)
        self.assertIs(bodies[0], bodies[1])
        self.assertIn('key', got)
        self.assertEqual(self.ask(lambda o, n, b: None), {'keep': False, 'reason': 'no_answer'})

    def test_a_forged_answer_gives_no_key(self):
        def send(origin, name, body):
            got = self.server.send(origin, name, body)
            got['space_mb'] = 5000
            return got
        self.assertFalse(self.ask(send).get('box'))

    def test_start_fresh_only_with_the_servers_yes(self):
        self.ask()
        self.assertTrue(tcguest.start_fresh('https://erp.example.com', self.TICKET, '1' * 32, 'office-7', 'e' * 32,
                                            self.sign, self.server.send))
        self.assertEqual(self.signed.decode().split('\n')[0], 'tc-guest-fresh-v2')
        self.assertFalse(tcguest.start_fresh('https://erp.example.com', self.TICKET, '1' * 32, 'office-7', 'e' * 32,
                                             self.sign, lambda o, n, b: None))
        other = 'v1.' + '2' * 32 + '.' + 's' * 30
        self.assertFalse(tcguest.start_fresh('https://erp.example.com', other, '2' * 32, 'office-7', 'e' * 32,
                                             self.sign, self.server.send), 'a session given no box: not_open')

    def test_the_guest_signin_address(self):
        self.assertEqual(tcguest.guest_signin_url('https://erp.example.com'), 'https://erp.example.com'
                         '/api/method/erpnext_drive_integrations.portal.sso.start_signin?guest=1')
        self.assertEqual(tcguest.guest_signin_url(''), '')


@unittest.skipUnless(LINUX, 'Linux only: openssl with keys through pipes (/dev/stdin, /dev/fd)')
class OpensslOnLinux(unittest.TestCase):
    def test_x25519_through_openssl_agrees_with_rfc_7748(self):
        private, seal_hex = tcguest.new_seal()
        self.assertEqual(len(seal_hex), 64)
        other = os.urandom(32)
        shared = tcguest.shared_secret(private, standin.public(other).hex())
        self.assertEqual(shared, standin.x25519(other, bytes.fromhex(seal_hex)))
        with self.assertRaises(tcguest.Failed):
            tcguest.shared_secret(private, '00' * 32)


class Wiring(unittest.TestCase):
    def test_the_units_and_the_image(self):
        unit = (UNITS / 'thinclient-room.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-room start', unit)
        for later in ('thinclient-profile-ctl.service', 'thinclient-stick-good.service',
                      'thinclient-buildvm-check.service', 'thinclient-host-mode.service'):
            self.assertIn(later, unit.split('Before=')[1].split('\n')[0])
        self.assertIn('OnUnitActiveSec=1h', (UNITS / 'thinclient-room-report.timer').read_text(encoding='utf-8'))
        custom = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-room.service thinclient-room-report.timer', custom)
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-room"', custom)
        for name in ('thinclient-personal.service', 'thinclient-web.service'):
            self.assertIn('-/run/thinclient-room ', (UNITS / name).read_text(encoding='utf-8'), name)

    def test_the_tool_loads(self):
        path = RFS / 'usr/local/sbin/thinclient-room'
        loader = importlib.machinery.SourceFileLoader('thinclient_room', str(path))
        spec = importlib.util.spec_from_loader('thinclient_room', loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        self.assertEqual(module.part_device('/dev/nvme0n1', 8), '/dev/nvme0n1p8')
        self.assertEqual(module.part_device('/dev/sda', 8), '/dev/sda8')
        self.assertEqual(module.cmdline_value('a tc_desk=2 b', 'tc_desk'), '2')


if __name__ == '__main__':
    unittest.main()
