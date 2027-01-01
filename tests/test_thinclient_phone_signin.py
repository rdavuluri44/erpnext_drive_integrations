"""Signing in on a computer with a two-character code from the phone, the thin client's part A (P422; owner, 1 January
2027): the number in the air (legacy and extended reports, the management socket's), our service number and the
minimum signal, each number once, the dark-screen rule, the signed line forms, no number in a log line, no calls while
a desk waits, the host that stops listening while a desk holds the controller, and "listening" in phone-offered's
answer (no working Bluetooth: no line).

The image's own files are imported for real (tcphone, tcproof, tcbt, tchost, tcsettings, thinclient.py,
thinclient-desk, thinclient-consent-host); the radio, the controller and the ERP are fakes, the clock is faked.
Written with AI assistance (Claude)."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(MODULE))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import tcbt  # noqa: E402
import tchost  # noqa: E402
import tcphone  # noqa: E402
import tcproof  # noqa: E402
import tcsettings  # noqa: E402

LINUX = sys.platform.startswith('linux')
N1 = bytes.fromhex('0123456789abcdef')
N2 = bytes.fromhex('fedcba9876543210')
R1 = hashlib.sha256(N1).hexdigest()
R2 = hashlib.sha256(N2).hexdigest()
F = '0f' * 16
SITE = 'https://desk.example.com'


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def service_data(number, uuid=tcphone.UUID_LE):
    """Flags, then our 128-bit service data: 3 + 2 + 16 + 8 = 29 of 31 bytes."""
    return bytes([2, 0x01, 0x06]) + bytes([1 + len(uuid) + len(number), tcphone.AD_SERVICE_DATA_128]) + uuid + number


def rssi_byte(rssi):
    return rssi & 0xff


def legacy_report(data, rssi, extra=()):
    reports = [(data, rssi)] + list(extra)
    body = bytes([tcphone.LE_ADV_REPORT, len(reports)])
    for d, r in reports:
        body += bytes([0x00, 0x01]) + bytes(range(6)) + bytes([len(d)]) + d + bytes([rssi_byte(r)])
    return bytes([tcbt.EVT, tcphone.EVT_LE_META, len(body)]) + body


def extended_report(data, rssi, status=0):
    kind = 0x0013 | status << 5          # connectable, scannable, legacy PDU; data status in bits 5 and 6
    one = (struct.pack('<H', kind) + bytes([0x01]) + bytes(range(6)) + bytes([1, 0, 0xff, 0x7f, rssi_byte(rssi)])
           + struct.pack('<H', 0) + bytes([0]) + bytes(6) + bytes([len(data)]) + data)
    body = bytes([tcphone.LE_EXT_ADV_REPORT, 1]) + one
    return bytes([tcbt.EVT, tcphone.EVT_LE_META, len(body)]) + body


def mgmt_found(data, rssi, monitor=False):
    body = bytes(range(6)) + bytes([1, rssi_byte(rssi)]) + struct.pack('<I', 0) + struct.pack('<H', len(data)) + data
    code = tcphone.MGMT_EV_DEVICE_FOUND
    if monitor:
        body = struct.pack('<H', 0) + body
        code = tcphone.MGMT_EV_ADV_MONITOR_DEVICE_FOUND
    return struct.pack('<HHH', code, 0, len(body)) + body


class Air(unittest.TestCase):
    def test_a_legacy_report(self):
        self.assertEqual(tcphone.hci_reports(legacy_report(service_data(N1), -60)), [(service_data(N1), -60)])
        self.assertEqual(tcphone.ad_number(service_data(N1)), N1)

    def test_several_reports_in_one_event(self):
        got = tcphone.hci_reports(legacy_report(service_data(N1), -60, [(service_data(N2), -70)]))
        self.assertEqual([tcphone.ad_number(d) for d, _ in got], [N1, N2])
        self.assertEqual([r for _, r in got], [-60, -70])

    def test_an_extended_report_complete_only(self):
        self.assertEqual(tcphone.hci_reports(extended_report(service_data(N1), -55)), [(service_data(N1), -55)])
        self.assertEqual(tcphone.hci_reports(extended_report(service_data(N1), -55, status=1)), [])   # more to come
        self.assertEqual(tcphone.hci_reports(extended_report(service_data(N1), -55, status=2)), [])   # cut short

    def test_no_signal_strength_and_other_events(self):
        self.assertEqual(tcphone.hci_reports(legacy_report(service_data(N1), 127)), [])
        self.assertEqual(tcphone.hci_reports(bytes([tcbt.EVT, 0x0e, 0x04, 0x01, 0x03, 0x0c, 0x00])), [])
        self.assertEqual(tcphone.hci_reports(legacy_report(service_data(N1), -60)[:-3]), [])   # cut short

    def test_the_management_sockets_reports(self):
        self.assertEqual(tcphone.mgmt_reports(mgmt_found(service_data(N1), -65)), [(service_data(N1), -65)])
        self.assertEqual(tcphone.mgmt_reports(mgmt_found(service_data(N1), -65, monitor=True)),
                         [(service_data(N1), -65)])
        self.assertEqual(tcphone.mgmt_reports(struct.pack('<HHH', 0x0006, 0, 0)), [])

    def test_only_our_service_number_with_eight_bytes(self):
        other = bytes(reversed(bytes.fromhex('0000fe2c00001000800000805f9b34fb')))
        self.assertIsNone(tcphone.ad_number(service_data(N1, other)))
        self.assertIsNone(tcphone.ad_number(service_data(N1[:7])))
        self.assertIsNone(tcphone.ad_number(service_data(N1 + b'\x00')))
        self.assertIsNone(tcphone.ad_number(bytes([0x11, 0x07]) + tcphone.UUID_LE))   # as a service, not data
        self.assertIsNone(tcphone.ad_number(b'\x1f\x21'))                             # a length past the end
        self.assertEqual(tcphone.UUID_LE.hex(), '56592a6ae6ebc6a65a417f9b8209077e')

    def test_the_scan_commands(self):
        legacy = tcphone.scan_commands(False)
        extended = tcphone.scan_commands(True)
        self.assertEqual([op for _, op in legacy], [0x0c01, 0x2001, 0x200b, 0x200c])
        self.assertEqual([op for _, op in extended], [0x0c01, 0x2001, 0x2041, 0x2042])
        enable = dict((op, p) for p, op in legacy)[0x200c]
        self.assertEqual(enable, bytes([tcbt.CMD, 0x0c, 0x20, 2, 1, 0]))   # on, duplicates not filtered
        params = dict((op, p) for p, op in legacy)[0x200b]
        self.assertEqual(params[4], 0)                                     # passive: nothing is sent
        self.assertEqual(tcphone.command_status(bytes([tcbt.EVT, 0x0e, 4, 1, 0x0c, 0x20, 0x00]), 0x200c), 0)
        self.assertEqual(tcphone.command_status(bytes([tcbt.EVT, 0x0f, 4, 0x01, 1, 0x41, 0x20]), 0x2041), 1)
        self.assertIsNone(tcphone.command_status(bytes([tcbt.EVT, 0x0e, 4, 1, 0x0c, 0x20, 0x00]), 0x200b))

    def test_the_monitor_pattern(self):
        params = tcphone.monitor_params()
        self.assertEqual(params[:4], bytes([1, 0x21, 0, 16]))
        self.assertEqual(params[4:20], tcphone.UUID_LE)
        self.assertEqual(len(params), 4 + 31)

    def test_the_desk_message(self):
        value = tcphone.desk_message(N1, -61)
        self.assertEqual(value, {'n': N1.hex(), 'rssi': -61})
        self.assertEqual(tcphone.read_desk_message(value), (N1, -61))
        for bad in ({'n': N1.hex()}, {'n': 'xyz', 'rssi': -61}, {'n': N1.hex(), 'rssi': True},
                    {'n': N1.hex(), 'rssi': -61, 'more': 1}, 'text', {'listening': True}):
            self.assertIsNone(tcphone.read_desk_message(bad))
        self.assertIs(tcphone.read_host_listening(tcphone.host_listening_message(True)), True)
        self.assertIs(tcphone.read_host_listening(tcphone.host_listening_message(False)), False)
        for bad in ({'listening': 1}, {'listening': True, 'n': 'x'}, value, None):
            self.assertIsNone(tcphone.read_host_listening(bad))

    def test_the_adapters_power_and_its_going(self):
        on = struct.pack('<HHHI', tcphone.MGMT_EV_NEW_SETTINGS, 0, 4, 0x41)
        off = struct.pack('<HHHI', tcphone.MGMT_EV_NEW_SETTINGS, 0, 4, 0x40)
        gone = struct.pack('<HHH', tcphone.MGMT_EV_INDEX_REMOVED, 0, 0)
        self.assertIs(tcphone.mgmt_powered(on, 0), True)
        self.assertIs(tcphone.mgmt_powered(off, 0), False)
        self.assertEqual(tcphone.mgmt_powered(gone, 0), 'gone')
        self.assertIsNone(tcphone.mgmt_powered(on, 1))                 # another adapter
        self.assertIsNone(tcphone.mgmt_powered(mgmt_found(service_data(N1), -60), 0))


class FakeAsker:
    def __init__(self):
        self.calls = []
        self.offer = {'sign_in': True, 'unlock': True, 'minimum_signal': None}
        self.show = True
        self.typed_answer = lambda secret: {'result': 'wrong_code'}
        self.state_answer = {'result': 'waiting', 'note': None}

    @staticmethod
    def secret_of(r):
        return r[::-1]

    def offered(self):
        self.calls.append(('offered',))
        return self.offer

    def heard(self, r, place):
        self.calls.append(('heard', r, place))
        if not self.show:
            return {'result': 'quiet'}
        return {'result': 'show', 'secret': self.secret_of(r), 'seconds_left': 15}

    def typed(self, secret, characters, browser):
        self.calls.append(('typed', secret, characters, browser))
        return self.typed_answer(secret)

    def state(self, secret, end=''):
        self.calls.append(('state', secret, end))
        return dict(self.state_answer)

    def of(self, kind):
        return [c for c in self.calls if c[0] == kind]


class DeskSide(unittest.TestCase):
    def make(self, place='out', dark=False, ours=None):
        self.asker, self.clock, self.logs = FakeAsker(), Clock(), []
        self.world = {'place': place, 'dark': dark}
        ours = ours or {'sign_in': True, 'unlock': True, 'minimum_signal': -75}
        phone = tcphone.Phone(self.asker, lambda: self.world['place'], dark=lambda: self.world['dark'],
                              ours=lambda: dict(ours), clock=self.clock, log=self.logs.append, sleep=lambda s: None)
        phone.spawn = lambda call: None if call == phone._poll else call()   # the once-a-second loop: by hand here
        phone.refresh_offered()
        self.asker.calls.clear()
        return phone

    # -- the minimum signal and our service number --
    def test_below_the_minimum_signal_no_notice(self):
        phone = self.make()
        phone.number(N1, -76)
        self.assertEqual(self.asker.of('heard'), [])
        self.assertEqual(phone.starts, {})
        phone.number(N1, -75)
        self.assertEqual(self.asker.of('heard'), [('heard', R1, 'out')])

    def test_the_erps_minimum_signal_wins(self):
        phone = self.make()
        self.asker.offer = {'sign_in': True, 'unlock': True, 'minimum_signal': -60}
        phone.refresh_offered()
        phone.number(N1, -70)
        self.assertEqual(self.asker.of('heard'), [])
        phone.number(N1, -59)
        self.assertEqual(len(self.asker.of('heard')), 1)

    def test_not_a_number(self):
        phone = self.make()
        phone.number(N1[:7], -50)
        phone.number('0123456789abcdef', -50)
        self.assertEqual(self.asker.calls, [])

    # -- once per number --
    def test_each_number_once(self):
        phone = self.make()
        self.asker.show = False
        for _ in range(5):
            phone.number(N1, -50)
            self.clock.now += 2
        self.assertEqual(self.asker.of('heard'), [('heard', R1, 'out')])
        self.assertIsNone(phone.starts.get(R1))            # no field: N is not kept
        self.clock.now += tcphone.REMEMBER_SECONDS - 20
        phone.tick()
        phone.number(N1, -50)
        self.assertEqual(len(self.asker.of('heard')), 1)    # still within the 15 minutes
        phone.number(N2, -50)
        self.assertEqual(len(self.asker.of('heard')), 2)    # another number is another start

    # -- many numbers at once --
    def test_a_thousand_made_up_numbers_then_a_real_one_when_room_comes_back(self):
        phone = self.make()
        self.asker.show = False                              # the ERP knows none of them
        for i in range(1000):
            phone.number(struct.pack('>Q', 0x1000 + i), -50)
        self.assertEqual(len(self.asker.of('heard')), tcphone.NEW_BURST)
        self.assertLessEqual(len(phone.starts), tcphone.STARTS_MOST)
        self.assertEqual(len(phone.remembered), tcphone.NEW_BURST)   # the dropped ones are not remembered
        self.assertEqual(sum('not taken' in line for line in self.logs), 1)   # said once, never which
        phone.number(N1, -50)                                # a real phone during the flood: not taken yet
        self.assertNotIn(R1, phone.remembered)
        self.clock.now += tcphone.NEW_EVERY
        self.asker.show = True
        phone.number(N1, -50)                                # heard again once room came back: taken
        self.assertEqual(self.asker.of('heard')[-1], ('heard', R1, 'out'))
        self.assertTrue(phone.window()['show'])

    def test_room_for_new_numbers_comes_back_one_every_few_seconds(self):
        self.assertTrue(1 <= tcphone.NEW_EVERY <= 3)
        phone = self.make()
        self.asker.show = False
        made = iter(range(0x4000, 0x10000))

        def flood(count=50):
            for _ in range(count):
                phone.number(struct.pack('>Q', next(made)), -50)
        flood(1000)
        self.assertEqual(len(self.asker.of('heard')), tcphone.NEW_BURST)
        self.clock.now += tcphone.NEW_EVERY / 2
        flood()
        self.assertEqual(len(self.asker.of('heard')), tcphone.NEW_BURST)    # not yet
        self.clock.now += tcphone.NEW_EVERY / 2
        for step in range(1, 21):                            # the flood goes on: one new number every NEW_EVERY s
            flood()
            self.assertEqual(len(self.asker.of('heard')), tcphone.NEW_BURST + step)
            self.clock.now += tcphone.NEW_EVERY
        self.clock.now += tcphone.NEW_BURST * tcphone.NEW_EVERY * 10   # a long quiet: the burst is back, no more
        before = len(self.asker.of('heard'))
        flood(1000)
        self.assertEqual(len(self.asker.of('heard')) - before, tcphone.NEW_BURST)

    def test_at_most_four_questions_at_once(self):
        phone = self.make()
        waiting = []
        phone.spawn = lambda call: waiting.append(call) if call != phone._poll else None
        numbers = [struct.pack('>Q', 0x2000 + i) for i in range(10)]
        for n in numbers:
            phone.number(n, -50)
        self.assertEqual(len(waiting), tcphone.ASKING_MOST)
        self.assertEqual(len(phone.starts), tcphone.ASKING_MOST)
        self.assertEqual(phone.remembered, {})               # the others: dropped, not remembered
        for call in waiting:
            call()
        phone.number(numbers[-1], -50)                       # heard again once there is room: asked
        self.assertEqual(len(waiting), tcphone.ASKING_MOST + 1)

    def test_no_thread_to_be_had_drops_that_start(self):
        phone = self.make()

        def no_thread(call):
            raise RuntimeError("can't start new thread")
        phone.spawn = no_thread
        phone.number(N1, -50)                                # nothing escapes to the listener
        self.assertEqual(phone.starts, {})
        self.assertNotIn(R1, phone.remembered)

    def test_remembered_numbers_have_a_ceiling(self):
        phone = self.make()
        phone.remembered = {f'{i:064x}': self.clock.now + 10 + i for i in range(tcphone.REMEMBERED_MOST)}
        phone.remembered['old'] = self.clock.now - 1            # gone already
        start = tcphone.Start(N1, R1, self.clock.now)
        phone._forget(start)
        self.assertEqual(len(phone.remembered), tcphone.REMEMBERED_MOST)
        self.assertIn(R1, phone.remembered)                  # the newest stays; the soonest to go went
        self.assertNotIn(f'{0:064x}', phone.remembered)

    def test_a_number_heard_again_while_its_field_is_open_is_not_asked_again(self):
        phone = self.make()
        phone.number(N1, -50)
        phone.number(N1, -50)
        self.assertEqual(len(self.asker.of('heard')), 1)
        self.assertTrue(phone.window()['show'])

    def test_a_lost_answer_is_asked_once_more(self):
        phone = self.make()
        answers = [{'result': 'none'}, {'result': 'show', 'secret': 'a' * 64, 'seconds_left': 12}]
        phone.asker.heard = lambda r, place: (self.asker.calls.append(('heard', r)), answers.pop(0))[1]
        phone.number(N1, -50)
        self.assertEqual(len(self.asker.of('heard')), 2)
        self.assertEqual(phone.window(), {'show': True, 'seconds_left': 12, 'place': 'out', 'quiet': False})

    # -- who takes numbers --
    def test_signed_in_nobody_takes_and_a_locked_desk_needs_unlocking(self):
        phone = self.make(place=None)
        self.assertFalse(phone.wants_numbers())
        phone.number(N1, -50)
        self.assertEqual(self.asker.of('heard'), [])
        self.world['place'] = 'locked'
        self.assertTrue(phone.wants_numbers())
        phone.number(N2, -50)
        self.assertEqual(self.asker.of('heard'), [('heard', R2, 'locked')])
        locked = self.make(place='locked', ours={'sign_in': True, 'unlock': False, 'minimum_signal': -75})
        self.assertFalse(locked.wants_numbers())

    def test_no_kept_answer_no_listening(self):
        phone = self.make()
        self.asker.offer = None
        phone.offer = None
        phone.refresh_offered()
        self.assertFalse(phone.wants_numbers())
        phone.number(N1, -50)
        self.assertEqual(self.asker.of('heard'), [])
        self.assertEqual(phone.offered_answer(), {'unknown': True, 'listening': False})

    def test_offered(self):
        phone = self.make()
        phone.listeners.append(lambda: True)
        self.assertEqual(phone.offered_answer(), {'sign_in': True, 'unlock': True, 'listening': True})
        self.clock.now += tcphone.OFFERED_FRESH + 1          # older than 15 minutes counts as none
        self.asker.offer = None
        self.assertEqual(phone.offered_answer(), {'unknown': True, 'listening': False})
        self.asker.offer = {'sign_in': True, 'unlock': False, 'minimum_signal': None}
        self.assertEqual(phone.offered_answer(wait=True), {'sign_in': True, 'unlock': False, 'listening': True})
        off = self.make(ours={'sign_in': False, 'unlock': True, 'minimum_signal': -75})
        self.assertEqual(off.offered_answer(wait=True), {'sign_in': False, 'unlock': False, 'listening': False})
        self.assertEqual(self.asker.calls, [])              # our own switch off: nothing is asked

    # -- no working Bluetooth: no line (P422, 1 January 2027) --
    def test_listening_only_while_it_really_runs(self):
        phone = self.make()
        radio = {'on': False}
        phone.listeners.append(lambda: radio['on'])
        self.assertIs(phone.offered_answer()['listening'], False)    # no adapter, switched off, gone
        radio['on'] = True
        self.assertIs(phone.offered_answer()['listening'], True)
        radio['on'] = False
        self.assertIs(phone.offered_answer()['listening'], False)    # it went: the line goes

    def test_with_wait_the_answer_waits_for_listening_within_the_three_seconds(self):
        phone = self.make()
        radio = {'on': False}
        phone.listeners.append(lambda: radio['on'])
        began = self.clock.now

        def sleep(seconds):
            self.clock.now += seconds
            if self.clock.now - began >= 1.5:               # our listener comes up 1.5 s after the way is on
                radio['on'] = True
        phone.sleep = sleep
        self.assertIs(phone.offered_answer(wait=True)['listening'], True)
        self.assertLess(self.clock.now - began, 2)
        radio['on'] = False                                  # no radio at all: it gives up in time
        phone.sleep = lambda seconds: setattr(self.clock, 'now', self.clock.now + seconds)
        began = self.clock.now
        self.assertIs(phone.offered_answer(wait=True)['listening'], False)
        self.assertLessEqual(self.clock.now - began,
                             tcphone.OFFERED_WAIT - tcphone.ANSWER_MARGIN + tcphone.LISTEN_WAIT_STEP + 1e-6)
        began = self.clock.now
        phone.offered_answer()                               # without wait: from memory, no waiting
        self.world['place'] = None
        phone.offered_answer(wait=True)                      # someone signed in: nobody listens for it, no waiting
        self.assertEqual(self.clock.now, began)

    def test_listening_through_the_host(self):
        phone = self.make()
        self.assertIs(phone.offered_answer()['listening'], False)
        phone.request('phone-host', {'listening': True}, True)
        self.assertIs(phone.offered_answer()['listening'], True)
        phone.request('phone-host', {'listening': False}, True)       # another desk borrowed the radio for a QR
        self.assertIs(phone.offered_answer()['listening'], False)
        phone.request('phone-host', {'listening': True}, True)
        self.clock.now += tcphone.LISTEN_FRESH                        # the host's word is old: no line
        self.assertIs(phone.offered_answer()['listening'], False)
        with self.assertRaises(PermissionError):
            phone.request('phone-host', {'listening': True}, False)
        phone.request('phone-host', {'listening': 'yes'}, True)       # not a true or false: nothing changes
        self.assertIs(phone.offered_answer()['listening'], False)

    # -- the dark screen --
    def test_a_dark_screen_asks_only_when_touched_while_it_still_hears(self):
        phone = self.make(dark=True)
        phone.number(N1, -50)
        self.assertEqual(self.asker.of('heard'), [])
        self.assertFalse(phone.window()['show'])
        self.clock.now += 2
        phone.number(N1, -50)                               # still heard
        self.clock.now += tcphone.DARK_HEARD_SECONDS
        self.world['dark'] = False
        phone.woken()                                        # heard 3 s ago: it asks
        self.assertEqual(self.asker.of('heard'), [('heard', R1, 'out')])
        self.assertTrue(phone.window()['show'])

    def test_a_dark_screen_touched_too_late_asks_nothing(self):
        phone = self.make(dark=True)
        phone.number(N1, -50)
        self.clock.now += tcphone.DARK_HEARD_SECONDS + 1
        phone.woken()
        self.assertEqual(self.asker.of('heard'), [])
        self.clock.now += 1
        phone.number(N1, -50)                               # heard again, still dark: kept, not asked
        self.assertEqual(self.asker.of('heard'), [])
        phone.woken()
        self.assertEqual(len(self.asker.of('heard')), 1)

    def test_a_number_kept_for_a_dark_screen_is_asked_when_heard_again_on_a_lit_screen(self):
        phone = self.make(dark=True)
        looks = []
        phone.dark = lambda: (looks.append(self.clock.now), self.world['dark'])[1]
        phone.number(N1, -50)
        self.clock.now += 0.5
        phone.number(N1, -50)                               # heard again within a second: the screen is not asked
        self.assertEqual(len(looks), 1)
        self.clock.now += tcphone.DARK_HEARD_SECONDS + 1     # lit by something else than a touch here, or touched
        self.world['dark'] = False                           # more than 3 s after the number was last heard
        phone.woken()
        self.assertEqual(self.asker.of('heard'), [])
        phone.number(N1, -50)                               # heard again, the screen lit: asked now
        self.assertEqual(self.asker.of('heard'), [('heard', R1, 'out')])
        self.assertTrue(phone.window()['show'])
        phone.number(N1, -50)                               # open: not asked again
        self.assertEqual(len(self.asker.of('heard')), 1)

    def test_a_number_kept_for_a_dark_screen_goes(self):
        phone = self.make(dark=True)
        phone.number(N1, -50)
        self.clock.now += tcphone.DARK_KEEP_SECONDS + 1
        phone.tick()
        self.assertEqual(phone.starts, {})

    # -- no calls while waiting --
    def test_a_desk_that_waits_calls_nothing_but_offered(self):
        phone = self.make()
        for _ in range(int(tcphone.OFFERED_EVERY) * 2):
            phone.tick()
            self.assertFalse(phone.poll_once())
            self.clock.now += 1
        self.assertEqual({c[0] for c in self.asker.calls}, {'offered'})
        self.assertEqual(len(self.asker.calls), 2)          # every 10 minutes, at most
        off = self.make(ours={'sign_in': False, 'unlock': False, 'minimum_signal': -75})
        for _ in range(700):
            off.tick()
            self.clock.now += 1
        self.assertEqual(self.asker.calls, [])

    def test_state_once_a_second_only_while_the_field_is_open(self):
        phone = self.make()
        phone.number(N1, -50)
        self.assertTrue(phone.poll_once())
        self.assertEqual(self.asker.of('state'), [('state', self.asker.secret_of(R1), '')])
        self.clock.now += tcphone.CODE_SECONDS + tcphone.LATE_SECONDS
        self.assertFalse(phone.poll_once())                  # the time is over: nothing more is asked
        self.assertEqual(len(self.asker.of('state')), 1)
        self.assertFalse(phone.window()['show'])

    def test_typed_at_another_pc_closes_the_field(self):
        phone = self.make()
        phone.number(N1, -50)
        self.asker.state_answer = {'result': 'typed', 'note': None}
        phone.poll_once()
        self.assertFalse(phone.window()['show'])
        self.assertFalse(phone.poll_once())

    # -- typing --
    def test_typed_carries_the_newest_secret_and_the_answer_says_which_start(self):
        phone = self.make()
        phone.number(N1, -50)
        self.clock.now += 3
        phone.number(N2, -50)
        self.asker.typed_answer = lambda secret: {'result': 'note', 'number_hash': R1, 'note': 'a-note'}
        got = phone.typed('ab', F)
        self.assertEqual(self.asker.of('typed'), [('typed', self.asker.secret_of(R2), 'AB', F)])
        self.assertEqual(got, {'result': 'note', 'note': 'a-note', 'number': N1.hex()})
        self.assertFalse(phone.window()['show'])              # a sign-in runs: no field
        self.asker.calls.clear()
        phone.poll_once()
        self.assertIn(('state', self.asker.secret_of(R1), ''), self.asker.calls)
        self.assertEqual(phone.end('signed_in'), {})
        self.assertIn(('state', self.asker.secret_of(R1), 'signed_in'), self.asker.calls)
        self.assertIsNone(phone.result().get('note'))

    def test_wait_then_the_note_comes_with_state(self):
        phone = self.make()
        phone.number(N1, -50)
        self.asker.typed_answer = lambda secret: {'result': 'wait', 'number_hash': R1}
        self.assertEqual(phone.typed('AB', F), {'result': 'wait'})
        self.assertEqual(phone.result(), {'state': 'waiting'})
        self.asker.state_answer = {'result': 'typed', 'note': 'later-note'}
        phone.poll_once()
        self.assertEqual(phone.result(), {'state': 'note', 'note': 'later-note', 'number': N1.hex()})

    def test_no_key_after_the_15_seconds(self):
        phone = self.make()
        phone.number(N1, -50)
        self.clock.now += tcphone.CODE_SECONDS
        self.assertEqual(phone.typed('AB', F), {'result': 'too_late'})
        self.assertEqual(self.asker.of('typed'), [])

    def test_a_typed_on_its_way_is_still_answered(self):
        phone = self.make()
        phone.number(N1, -50)
        self.clock.now += tcphone.CODE_SECONDS - 0.5

        def slow(secret):
            self.clock.now += 2                               # the answer arrives after the 15 seconds
            phone.poll_once()                                 # the once-a-second round meanwhile drops nothing
            return {'result': 'note', 'number_hash': R1, 'note': 'a-note'}
        self.asker.typed_answer = slow
        self.assertEqual(phone.typed('AB', F)['result'], 'note')

    def test_a_refusal_ends_the_field(self):
        phone = self.make()
        phone.number(N1, -50)
        self.assertEqual(phone.typed('AB', F), {'result': 'wrong_code'})
        self.assertFalse(phone.window()['show'])
        self.assertEqual(phone.typed('AB', F), {'result': 'too_late'})

    # -- the QR step (phone-qr) --
    def test_while_the_qr_runs_no_field_and_no_number(self):
        phone = self.make()
        phone.number(N1, -50)
        self.assertTrue(phone.window()['show'])
        self.assertEqual(phone.request('phone-qr', {'on': True}, False), {})     # the page's or the lock's, not root
        self.assertFalse(phone.window()['show'])
        self.assertFalse(phone.wants_numbers())          # our own listener closes: the Bluetooth is Chromium's
        phone.number(N2, -50)
        self.assertEqual([c[1] for c in self.asker.of('heard')], [R1])
        phone.request('phone-qr', {'on': False}, False)
        self.assertTrue(phone.wants_numbers())
        phone.number(N2, -50)
        self.assertEqual([c[1] for c in self.asker.of('heard')], [R1, R2])
        phone.request('phone-qr', {'on': True}, False)
        self.clock.now += tcphone.QR_MOST_SECONDS        # an end never told: over after its time
        self.assertTrue(phone.wants_numbers())
        phone.request('phone-qr', {'on': True}, False)
        phone.page_opens()                               # the kiosk starts again: over too
        self.assertTrue(phone.wants_numbers())

    # -- a busy ERP (not_available, limited) is asked again and ends nothing (contract draft 6, change 10) --
    def test_heard_is_asked_again_while_the_erp_is_busy(self):
        phone = self.make()
        answers = [{'result': 'not_available'}, {'result': 'limited'},
                   {'result': 'show', 'secret': 'a' * 64, 'seconds_left': 12}]
        phone.asker.heard = lambda r, place: (self.asker.calls.append(('heard', r)), answers.pop(0))[1]
        slept = []
        phone.sleep = slept.append
        phone.number(N1, -50)
        self.assertEqual(len(self.asker.of('heard')), 3)
        self.assertEqual(slept, [tcphone.HEARD_AGAIN_EVERY] * 2)
        self.assertTrue(phone.window()['show'])

    def test_heard_busy_only_while_the_number_is_still_heard_and_the_codes_seconds_last(self):
        for still in (True, False):
            phone = self.make()
            phone.asker.heard = lambda r, place: (self.asker.calls.append(('heard', r)), {'result': 'limited'})[1]
            at = []

            def sleep(seconds, phone=phone, still=still):
                self.clock.now += seconds
                if still:
                    phone.number(N1, -50)                    # the phone still sends its number
            phone.sleep = sleep
            first = self.clock.now
            real_heard = phone.asker.heard
            phone.asker.heard = lambda r, place: (at.append(self.clock.now), real_heard(r, place))[1]
            phone.number(N1, -50)
            if still:
                self.assertLessEqual(at[-1] - first, tcphone.CODE_SECONDS)
                self.assertGreater(len(at), 3)
            else:
                self.assertEqual(len(at), 3)                 # 0, 2 and 4 s: not heard for more than 3 s
            self.assertLessEqual(len(at), tcphone.HEARD_TRIES)
            self.assertFalse(phone.window()['show'])
            self.assertEqual(phone.untyped, [])              # no window, so nothing counts for the quiet

    def test_typed_is_asked_again_while_the_erp_is_busy(self):
        phone = self.make()
        phone.number(N1, -50)
        answers = [{'result': 'not_available'}, {'result': 'limited'},
                   {'result': 'note', 'number_hash': R1, 'note': 'a-note'}]
        self.asker.typed_answer = lambda secret: answers.pop(0)
        slept = []
        phone.sleep = slept.append
        self.assertEqual(phone.typed('AB', F), {'result': 'note', 'note': 'a-note', 'number': N1.hex()})
        self.assertEqual(len(self.asker.of('typed')), 3)
        self.assertEqual(len({c[1:] for c in self.asker.of('typed')}), 1)   # the same fields each time
        self.assertEqual(slept, [tcphone.STATE_EVERY] * 2)

    def test_typed_busy_throughout_stops_within_what_its_callers_wait(self):
        phone = self.make()
        phone.number(N1, -50)
        left = phone.window()['seconds_left']
        at = []
        self.asker.typed_answer = lambda secret: (at.append(self.clock.now), {'result': 'not_available'})[1]

        def sleep(seconds):
            self.clock.now += seconds
        phone.sleep = sleep
        first = self.clock.now
        self.assertEqual(phone.typed('AB', F), {'result': 'not_available'})
        self.assertGreater(len(at), 2)
        self.assertLessEqual(at[-1] - first + tcphone.ASK_SECONDS, tcphone.TYPED_MOST_SECONDS)
        self.assertLess(at[-1] - first, left)                # each try left within the code's seconds
        self.assertLessEqual(tcphone.TYPED_MOST_SECONDS, 15 - 5)   # the page's and the lock's 15 s, with room

    def http_asker(self, statuses, answer):
        """A real Asker whose POSTs get these HTTP statuses first (an empty body), then `answer` with 200."""
        seq = iter(statuses)

        def post(url, body, timeout):
            kind = url.rsplit('.', 1)[-1]
            self.asker.calls.append((kind, json.loads(body).get('end', '')))
            status = next(seq, 200)
            return (status, b'') if status != 200 else (200, json.dumps({'message': answer}).encode())
        return tcphone.Asker(proof=FakeProof(), machine_key_fn=lambda: 'c' * 32, desk_url_fn=lambda: SITE + '/app',
                             post_fn=post, get_fn=lambda url, timeout: (500, b''))

    def test_http_busy_answers_to_heard_are_asked_again_and_the_field_opens(self):
        for statuses in ([429, 429, 429], [502, 503, 502]):
            phone = self.make()
            phone.asker = self.http_asker(statuses, {'ok': True, 'show': True, 'secret': 'a' * 64,
                                                     'seconds_left': 12})
            slept = []

            def sleep(seconds, phone=phone):
                slept.append(seconds)
                self.clock.now += seconds
                phone.number(N1, -50)                        # the phone still sends its number
            phone.sleep = sleep
            phone.number(N1, -50)
            self.assertEqual(len(self.asker.of('heard')), 4, statuses)   # more than a lost answer's two tries
            self.assertEqual(slept, [tcphone.HEARD_AGAIN_EVERY] * 3)
            self.assertTrue(phone.window()['show'])
            self.assertNotIn(R1, phone.remembered)
            self.asker.calls.clear()

    def test_http_busy_answers_to_typed_and_the_end_end_nothing(self):
        phone = self.make()
        phone.number(N1, -50)
        phone.asker = self.http_asker([503, 429], {'ok': True, 'number_hash': R1, 'note': 'a-note'})
        phone.sleep = lambda seconds: setattr(self.clock, 'now', self.clock.now + seconds)
        self.assertEqual(phone.typed('AB', F), {'result': 'note', 'note': 'a-note', 'number': N1.hex()})
        self.assertEqual(len(self.asker.of('typed')), 3)
        phone.asker = self.http_asker([429, 502, 503], {'ok': True, 'state': 'ended', 'accepted': True})
        self.asker.calls.clear()
        phone.end('signed_in')
        self.assertEqual(self.asker.of('state'), [('state', 'signed_in')] * 4)
        self.assertEqual(phone.result()['told'], 'accepted')

    def test_a_busy_state_keeps_the_field_and_counts_nothing_for_the_quiet(self):
        phone = self.make()
        self.asker.state_answer = {'result': 'not_available'}
        for i in range(1, tcphone.QUIET_WINDOWS + 2):
            phone.number(bytes([0x60 + i]) * 8, -50)
            phone.poll_once()
            self.assertTrue(phone.window()['show'])          # the field stays for its seconds
            self.clock.now += 1
        self.assertEqual(phone.untyped, [])
        self.assertFalse(phone.quiet())
        self.asker.state_answer = {'result': 'limited'}
        self.asker.typed_answer = lambda secret: {'result': 'wait', 'number_hash': secret[::-1]}
        self.assertEqual(phone.typed('AB', F), {'result': 'wait'})
        phone.poll_once()
        self.assertEqual(phone.result(), {'state': 'waiting'})   # a busy moment is not a failed sign-in

    # -- quiet after three windows with nothing typed (contract draft 6, change 6) --
    def test_three_windows_with_nothing_typed_make_it_quiet_for_five_minutes(self):
        phone = self.make()
        numbers = [bytes([i]) * 8 for i in range(1, 6)]
        for n in numbers[:3]:
            phone.number(n, -50)
            self.assertTrue(phone.window()['show'])
            self.clock.now += tcphone.CODE_SECONDS + tcphone.LATE_SECONDS
            phone.poll_once()                            # the time is over, nothing typed
        self.assertTrue(phone.quiet())
        heard = len(self.asker.of('heard'))
        phone.number(numbers[3], -50)
        self.assertEqual(len(self.asker.of('heard')), heard)     # not asked: no window opens by itself
        self.assertFalse(phone.window()['show'])
        self.clock.now += tcphone.QUIET_SECONDS
        self.assertFalse(phone.quiet())
        phone.number(numbers[3], -50)                    # not remembered while quiet: asked now
        self.assertEqual(len(self.asker.of('heard')), heard + 1)
        self.assertEqual((tcphone.QUIET_WINDOWS, tcphone.QUIET_WITHIN, tcphone.QUIET_SECONDS), (3, 300, 300))
        self.assertNotIn('quiet', json.dumps(tcsettings.DEFAULTS['phone_signin']))   # fixed, not a setting

    def quiet_now(self, phone):
        for i in range(1, tcphone.QUIET_WINDOWS + 1):
            phone.number(bytes([0x40 + i]) * 8, -50)
            self.clock.now += tcphone.CODE_SECONDS + tcphone.LATE_SECONDS
            phone.poll_once()
        self.assertTrue(phone.quiet())

    def test_the_window_says_whether_the_pc_keeps_quiet(self):
        phone = self.make()
        self.assertEqual(phone.window(), {'show': False, 'seconds_left': 0, 'place': '', 'quiet': False})
        self.quiet_now(phone)
        self.assertEqual(phone.request('phone-window', {}, False),
                         {'show': False, 'seconds_left': 0, 'place': '', 'quiet': True})
        phone.request('phone-qr', {'on': True}, False)       # the QR runs: nothing to press
        self.assertFalse(phone.window()['quiet'])
        phone.request('phone-qr', {'on': False}, False)
        self.assertTrue(phone.window()['quiet'])
        self.clock.now += tcphone.QUIET_SECONDS
        self.assertFalse(phone.window()['quiet'])            # over by itself

    def test_a_press_on_the_line_ends_the_quiet(self):
        phone = self.make()
        self.quiet_now(phone)
        heard = len(self.asker.of('heard'))
        self.assertEqual(phone.request('phone-wake', {}, False), {})   # the page's or the lock's, not root
        self.assertFalse(phone.quiet())
        self.assertFalse(phone.window()['quiet'])
        self.assertIn('the line was pressed: the quiet is over', self.logs)
        phone.number(N2, -50)                                # the phone still sends: a window opens again
        self.assertEqual(len(self.asker.of('heard')), heard + 1)
        self.assertTrue(phone.window()['show'])
        self.assertIn('phone-wake', tcphone.VERBS)
        self.assertNotIn('phone-wake', tcphone.ROOT_VERBS)

    def test_a_press_while_not_quiet_changes_nothing(self):
        phone = self.make()
        phone.request('phone-wake', {}, False)
        self.assertFalse(phone.quiet())
        self.assertNotIn('the line was pressed: the quiet is over', self.logs)

    def test_a_code_typed_at_another_pc_does_not_count_for_the_quiet(self):
        phone = self.make()
        self.asker.state_answer = {'result': 'typed', 'note': None}
        for i in range(1, 6):
            phone.number(bytes([i]) * 8, -50)
            phone.poll_once()
        self.assertFalse(phone.quiet())

    def test_the_phone_stopping_counts_and_windows_older_than_five_minutes_fall_out(self):
        phone = self.make()
        self.asker.state_answer = {'result': 'ended', 'note': None}
        for i in (1, 2):
            phone.number(bytes([i]) * 8, -50)
            phone.poll_once()
        self.clock.now += tcphone.QUIET_WITHIN
        for i in (3, 4):
            phone.number(bytes([i]) * 8, -50)
            phone.poll_once()
        self.assertFalse(phone.quiet())                  # the first two are older than 5 minutes
        phone.number(bytes([5]) * 8, -50)
        phone.poll_once()
        self.assertTrue(phone.quiet())

    def test_a_wrong_code_typed_here_does_not_count_for_the_quiet(self):
        phone = self.make()
        for i in range(1, 5):
            phone.number(bytes([i]) * 8, -50)
            self.assertEqual(phone.typed('AB', F), {'result': 'wrong_code'})
        self.assertFalse(phone.quiet())

    # -- how it ended: sent again while the ERP is busy, for 30 s (contract draft 6, changes 7 and 10) --
    def signed_in_here(self):
        phone = self.make()
        phone.number(N1, -50)
        self.asker.typed_answer = lambda secret: {'result': 'note', 'number_hash': R1, 'note': 'a-note'}
        phone.typed('AB', F)
        return phone

    def answers(self, phone, answers):
        slept, seq = [], iter(answers)

        def state(secret, end=''):
            self.asker.calls.append(('state', secret, end))
            return next(seq, answers[-1])
        self.asker.state = state
        phone.sleep = lambda seconds: (slept.append(seconds), setattr(self.clock, 'now', self.clock.now + seconds))
        return slept

    def test_end_is_sent_again_once_a_second_until_answered(self):
        phone = self.signed_in_here()
        slept = self.answers(phone, [{'result': 'none'}] * 3 + [{'result': 'ended', 'note': None}])
        phone.end('signed_in')
        ends = [c for c in self.asker.of('state') if c[2] == 'signed_in']
        self.assertEqual(len(ends), 4)
        self.assertEqual(slept, [tcphone.STATE_EVERY] * 3)       # never more often than once a second

    def ends(self, how):
        return len([c for c in self.asker.of('state') if c[2] == how])

    def test_a_real_refusal_stops_the_end_at_once(self):
        for code in ('not_proven', 'too_late', 'not_yours'):
            phone = self.signed_in_here()
            self.asker.calls.clear()
            self.answers(phone, [{'result': code}, {'result': 'ended', 'note': None}])
            phone.end('unlocked')
            self.assertEqual(self.ends('unlocked'), 1, code)
            self.assertEqual(phone.result()['told'], 'not_accepted')
            self.assertEqual(phone.result()['told_end'], 'unlocked')
            self.assertIn('how the sign-in ended was refused: ' + code, self.logs)

    def test_not_available_three_times_then_ok_is_accepted(self):
        phone = self.signed_in_here()
        slept = self.answers(phone, [{'result': 'not_available'}] * 3
                             + [{'result': 'ended', 'note': None, 'accepted': True}])
        phone.end('unlocked')
        self.assertEqual(self.ends('unlocked'), 4)
        self.assertEqual(slept, [tcphone.STATE_EVERY] * 3)
        self.assertEqual(phone.result(), {'state': 'none', 'told': 'accepted', 'told_end': 'unlocked'})

    def test_not_available_for_the_whole_30_seconds_is_not_accepted(self):
        for busy in ('not_available', 'none'):           # none: no answer or an HTTP error not in HTTP_BUSY
            phone = self.signed_in_here()
            self.asker.calls.clear()
            first = self.clock.now
            slept = self.answers(phone, [{'result': busy}])
            phone.end('unlocked')
            self.assertEqual(self.ends('unlocked'), tcphone.END_SECONDS // tcphone.STATE_EVERY + 1, busy)
            self.assertEqual(self.clock.now - first, tcphone.END_SECONDS)   # asked until 30 s after the first
            self.assertTrue(all(x == tcphone.STATE_EVERY for x in slept))    # never more often than once a second
            self.assertEqual(phone.result()['told'], 'not_accepted')
            self.assertIn('how the sign-in ended was never answered', self.logs)
        self.assertEqual(tcphone.END_SECONDS, 30)

    def test_accepted_false_stops_and_is_not_accepted(self):
        phone = self.signed_in_here()
        self.answers(phone, [{'result': 'ended', 'note': None, 'accepted': False}, {'result': 'none'}])
        phone.end('unlocked')
        self.assertEqual(self.ends('unlocked'), 1)
        self.assertEqual(phone.result()['told'], 'not_accepted')
        self.assertIn('how the sign-in ended was answered: not accepted', self.logs)

    def test_an_older_servers_ok_without_accepted_is_not_accepted(self):
        phone = self.signed_in_here()
        self.answers(phone, [{'result': 'ended', 'note': None}])
        phone.end('unlocked')
        self.assertEqual(self.ends('unlocked'), 1)          # answered: not asked again
        self.assertEqual(phone.result()['told'], 'not_accepted')
        self.assertIn('how the sign-in ended was answered: not accepted (no accepted in the answer)', self.logs)

    def test_an_end_with_nothing_to_tell_never_takes_an_earlier_word(self):
        phone = self.signed_in_here()
        self.answers(phone, [{'result': 'ended', 'note': None, 'accepted': True}])
        phone.end('unlocked')
        self.assertEqual(phone.result()['told'], 'accepted')
        self.assertEqual(phone.end('unlocked'), {})        # no sign-in runs any more: nothing is told
        self.assertEqual(phone.result(), {'state': 'none', 'told': 'not_accepted', 'told_end': 'unlocked'})

    def test_the_servers_exact_accepted_false_is_not_accepted(self):
        # the server's reviewer, 1 January 2027: exactly {"state": "ended", "accepted": false} through read_state
        for message, told in (({'ok': True, 'state': 'ended', 'accepted': False}, 'not_accepted'),
                              ({'ok': True, 'state': 'ended'}, 'not_accepted'),
                              ({'ok': True, 'state': 'ended', 'accepted': True}, 'accepted')):
            phone = self.signed_in_here()
            answer = tcphone.read_state(200, json.dumps({'message': message}).encode())
            self.answers(phone, [answer])
            phone.end('unlocked')
            self.assertEqual(self.ends('unlocked'), 1, message)
            self.assertEqual(phone.result()['told'], told, message)

    def test_end_is_never_sent_more_than_end_tries(self):
        phone = self.signed_in_here()
        self.answers(phone, [{'result': 'none'}])
        phone.sleep = lambda seconds: None                # a clock that does not move: the outer cap holds
        phone.end('failed')
        self.assertEqual(self.ends('failed'), tcphone.END_TRIES)
        self.assertEqual(tcphone.END_TRIES, tcphone.REMEMBER_SECONDS // tcphone.STATE_EVERY)

    def test_while_the_end_is_told_the_result_says_telling(self):
        phone = self.signed_in_here()
        seen = []
        phone.spawn = lambda call: seen.append(call)      # the telling thread not run yet
        phone.end('unlocked')
        self.assertEqual(phone.request('phone-result', {}, False),
                         {'state': 'none', 'told': 'telling', 'told_end': 'unlocked'})
        self.assertEqual(len(seen), 1)

    def test_the_characters_and_the_browser_in_their_forms(self):
        phone = self.make()
        phone.number(N1, -50)
        for chars, browser in (('A', F), ('ABC', F), ('AI', F), ('A1', F), ('AB', 'x' * 32), ('AB', F[:-1]), (None, F)):
            self.assertEqual(phone.typed(chars, browser), {'result': 'bad_request'})
        self.assertEqual(self.asker.of('typed'), [])

    def test_the_requests(self):
        phone = self.make()
        self.assertEqual(phone.request('phone-listen', {}, True), {'listen': True})
        with self.assertRaises(PermissionError):
            phone.request('phone-listen', {}, False)
        with self.assertRaises(PermissionError):
            phone.request('phone-number', {'n': N1.hex(), 'rssi': -50}, False)
        self.assertEqual(self.asker.of('heard'), [])
        phone.request('phone-number', {'n': N1.hex(), 'rssi': -50}, True)
        self.assertEqual(self.asker.of('heard'), [('heard', R1, 'out')])
        self.assertEqual(phone.request('phone-window', {}, False)['show'], True)
        with self.assertRaises(KeyError):
            phone.request('phone-other', {}, True)

    # -- N never in a log line --
    def test_no_number_secret_characters_or_note_in_a_log_line(self):
        phone = self.make()
        phone.number(N1, -50)
        phone.number(N2, -50)
        self.asker.typed_answer = lambda secret: {'result': 'note', 'number_hash': R2, 'note': 'the-note-text'}
        phone.typed('XY', F)
        phone.poll_once()
        phone.end('failed')
        logs = list(self.logs)
        dark = self.make(dark=True)
        dark.number(N1, -50)
        self.logs = logs + self.logs
        text = '\n'.join(self.logs)
        self.assertTrue(self.logs)
        for secret in (N1.hex(), N2.hex(), R1, R2, FakeAsker.secret_of(R1), FakeAsker.secret_of(R2), 'the-note-text',
                       'XY', N1.hex().upper()):
            self.assertNotIn(secret, text)


class Answers(unittest.TestCase):
    def body(self, message):
        return 200, json.dumps({'message': message}).encode()

    def test_offered(self):
        self.assertEqual(tcphone.read_offered(*self.body({'ok': True, 'sign_in': True, 'unlock': False,
                                                          'minimum_signal': -70})),
                         {'sign_in': True, 'unlock': False, 'minimum_signal': -70})
        self.assertEqual(tcphone.read_offered(*self.body({'ok': True, 'sign_in': True, 'unlock': False,
                                                          'minimum_signal': -20}))['minimum_signal'], None)
        for bad in ({'ok': True, 'sign_in': True}, {'ok': False, 'code': 'limited'}, {'ok': True, 'sign_in': 1,
                                                                                      'unlock': False}):
            self.assertIsNone(tcphone.read_offered(*self.body(bad)))
        self.assertIsNone(tcphone.read_offered(429, b''))

    def test_heard_typed_state(self):
        self.assertEqual(tcphone.read_heard(*self.body({'ok': True, 'show': True, 'secret': 'a' * 64,
                                                        'seconds_left': 30}))['seconds_left'], 15)
        self.assertEqual(tcphone.read_heard(*self.body({'ok': True, 'show': False})), {'result': 'quiet'})
        self.assertEqual(tcphone.read_heard(*self.body({'ok': False, 'code': 'not_proven'})), {'result': 'not_proven'})
        self.assertEqual(tcphone.read_heard(*self.body({'ok': True, 'show': True, 'secret': 'x'})), {'result': 'none'})
        self.assertEqual(tcphone.read_typed(*self.body({'ok': True, 'number_hash': R1, 'note': 'n'})),
                         {'result': 'note', 'number_hash': R1, 'note': 'n'})
        self.assertEqual(tcphone.read_typed(*self.body({'ok': True, 'number_hash': R1, 'wait': True})),
                         {'result': 'wait', 'number_hash': R1})
        self.assertEqual(tcphone.read_typed(*self.body({'ok': True, 'note': 'n'})), {'result': 'none'})
        self.assertEqual(tcphone.read_typed(*self.body({'ok': True, 'number_hash': R1, 'note': 'n' * 1001})),
                         {'result': 'none'})
        self.assertEqual(tcphone.read_state(*self.body({'ok': True, 'state': 'ended'})),
                         {'result': 'ended', 'note': None})
        for accepted in (True, False):                   # draft 6, changes 15 and 16
            self.assertEqual(tcphone.read_state(*self.body({'ok': True, 'state': 'ended', 'accepted': accepted})),
                             {'result': 'ended', 'note': None, 'accepted': accepted})
        self.assertEqual(tcphone.read_state(*self.body({'ok': True, 'state': 'ended', 'accepted': 'yes'})),
                         {'result': 'ended', 'note': None})
        self.assertEqual(tcphone.read_state(500, b''), {'result': 'none'})

    def test_http_429_502_and_503_are_the_erp_busy(self):
        for read in (tcphone.read_heard, tcphone.read_typed, tcphone.read_state):
            self.assertEqual(read(429, b''), {'result': 'limited'})
            self.assertEqual(read(502, b'<html>bad gateway</html>'), {'result': 'not_available'})
            self.assertEqual(read(503, b''), {'result': 'not_available'})
            for status in (400, 404, 500, 504):
                self.assertEqual(read(status, b''), {'result': 'none'}, status)
        for status in tcphone.HTTP_BUSY:
            self.assertIn(tcphone.HTTP_BUSY[status], tcphone.PASSING)
            self.assertIn(tcphone.HTTP_BUSY[status], tcphone.END_AGAIN)
            self.assertIsNone(tcphone.read_offered(status, b''))   # `offered`: no answer, today's page


class FakeProof:
    Refused = tcproof.Refused
    site = staticmethod(tcproof.site)

    def __init__(self):
        self.signed = []

    @staticmethod
    def node_device():
        return 'thinclient-1a2b3c-d2'

    def sign_with_session_key(self, data):
        self.signed.append(data)
        return {'key': 'k' * 64, 'signature': 'b' * 128}


class SignedLines(unittest.TestCase):
    def test_the_line_forms(self):
        self.assertEqual(tcproof.heard_text(SITE, 'c' * 32, 'thinclient-1a2b3c', R1, 'out'),
                         ('tc-heard-v1\n' + SITE + '\n' + 'c' * 32 + '\nthinclient-1a2b3c\n' + R1 + '\nout').encode())
        self.assertEqual(tcproof.typed_text(SITE, 'c' * 32, 'thinclient-1a2b3c', 'a' * 64, 'AB', F),
                         ('tc-typed-v1\n' + SITE + '\n' + 'c' * 32 + '\nthinclient-1a2b3c\n' + 'a' * 64 + '\nAB\n'
                          + F).encode())
        self.assertFalse(tcproof.heard_text(SITE, 'c' * 32, 'n', R1, 'out').endswith(b'\n'))

    def make(self, answer):
        self.posted, self.proof = [], FakeProof()

        def post(url, body, timeout):
            self.posted.append((url, json.loads(body)))
            return 200, json.dumps({'message': answer}).encode()
        return tcphone.Asker(proof=self.proof, machine_key_fn=lambda: 'c' * 32,
                             desk_url_fn=lambda: SITE + '/app', post_fn=post,
                             get_fn=lambda url, timeout: (200, json.dumps(
                                 {'message': {'ok': True, 'sign_in': True, 'unlock': True}}).encode()))

    def test_heard_is_signed_over_its_six_lines(self):
        asker = self.make({'ok': True, 'show': True, 'secret': 'a' * 64, 'seconds_left': 14})
        self.assertEqual(asker.heard(R1, 'locked')['result'], 'show')
        url, fields = self.posted[0]
        self.assertEqual(url, SITE + tcphone.HEARD_PATH)
        self.assertEqual(fields, {'machine_key': 'c' * 32, 'name': 'thinclient-1a2b3c-d2', 'number_hash': R1,
                                  'place': 'locked', 'signature': 'b' * 128})
        self.assertEqual(self.proof.signed, [tcproof.heard_text(SITE, 'c' * 32, 'thinclient-1a2b3c-d2', R1, 'locked')])
        self.assertNotIn(N1.hex(), json.dumps(self.posted))

    def test_typed_is_signed_over_its_seven_lines_and_state_is_not_signed(self):
        asker = self.make({'ok': True, 'number_hash': R1, 'note': 'n'})
        asker.typed('a' * 64, 'AB', F)
        url, fields = self.posted[0]
        self.assertEqual(url, SITE + tcphone.TYPED_PATH)
        self.assertEqual(set(fields), {'machine_key', 'name', 'secret', 'characters', 'browser', 'signature'})
        self.assertEqual(self.proof.signed[-1], tcproof.typed_text(SITE, 'c' * 32, 'thinclient-1a2b3c-d2', 'a' * 64,
                                                                   'AB', F))
        asker.state('a' * 64, 'signed_in')
        self.assertEqual(self.posted[-1], (SITE + tcphone.STATE_PATH, {'secret': 'a' * 64, 'end': 'signed_in'}))
        self.assertEqual(len(self.proof.signed), 1)

    def test_offered_is_a_get(self):
        asker = self.make({})
        self.assertEqual(asker.offered(), {'sign_in': True, 'unlock': True, 'minimum_signal': None})
        self.assertEqual(self.posted, [])

    def test_without_a_key_nothing_is_sent(self):
        asker = self.make({'ok': True})
        self.proof.sign_with_session_key = lambda data: (_ for _ in ()).throw(tcproof.Refused('no-key', 'no', 409))
        self.assertEqual(asker.heard(R1, 'out'), {'result': 'none'})
        self.assertEqual(self.posted, [])


class HostRules(unittest.TestCase):
    def test_the_desks_ask(self):
        self.assertEqual(tchost.parse_agent_line('{"phone": "listen"}', 1), ('phone', 'listen'))
        self.assertIsNone(tchost.parse_agent_line('{"phone": "number"}', 1))

    def test_forward_to_the_desks_that_asked_only(self):
        clock = Clock()
        forward = tcphone.Forward(clock)
        forward.asked(1)
        forward.asked(3)
        self.assertEqual(forward.listeners([1, 2]), [1])
        clock.now += tcphone.LISTEN_FRESH
        self.assertEqual(forward.listeners([1, 2, 3]), [])
        self.assertTrue(forward.due(N1, -70))
        self.assertFalse(forward.due(N1, -70))             # too soon, not stronger
        self.assertTrue(forward.due(N1, -60))              # stronger
        clock.now += tcphone.FORWARD_EVERY
        self.assertTrue(forward.due(N1, -80))

    def test_the_host_passes_new_numbers_a_burst_then_one_every_second(self):
        clock = Clock()
        forward = tcphone.Forward(clock)
        burst = min(tcphone.FORWARD_NEW_BURST, tcphone.FORWARD_ALL_BURST)
        passed = sum(forward.due(struct.pack('>Q', 0x3000 + i), -60) for i in range(1000))
        self.assertEqual(passed, burst)
        self.assertEqual(len(forward.sent), burst)         # the dropped ones are not kept
        self.assertFalse(forward.due(N1, -60))             # a real phone during the flood
        clock.now += tcphone.FORWARD_NEW_EVERY
        self.assertTrue(forward.due(N1, -60))              # room came back: passed on
        made = iter(range(0x5000, 0x10000))
        for _ in range(10):                                # the flood goes on: one new number every FORWARD_NEW_EVERY
            clock.now += tcphone.FORWARD_NEW_EVERY
            self.assertEqual(sum(forward.due(struct.pack('>Q', next(made)), -60) for _ in range(100)), 1)
        clock.now += 60
        forward.due(N2, -60)
        self.assertEqual(len(forward.sent), 1)             # a minute without passing them on: forgotten

    def test_one_cap_on_all_numbers_the_host_passes(self):
        clock = Clock()
        forward = tcphone.Forward(clock)
        known = [struct.pack('>Q', 0x6000 + i) for i in range(40)]
        for n in known:                                    # 40 numbers become known, one every FORWARD_NEW_EVERY
            clock.now += tcphone.FORWARD_NEW_EVERY
            self.assertTrue(forward.due(n, -60))
        clock.now += 1                                     # the room in all is full again
        self.assertEqual(sum(forward.due(n, -60) for n in known), tcphone.FORWARD_ALL_BURST)
        self.assertFalse(forward.due(N1, -60))             # a new number with no room in all: dropped, not kept
        self.assertNotIn(N1, forward.sent)
        per_step = round(tcphone.FORWARD_EVERY / tcphone.FORWARD_ALL_EVERY)
        for _ in range(10):                                # known ones each every FORWARD_EVERY: 20 a second in all
            clock.now += tcphone.FORWARD_EVERY
            self.assertEqual(sum(forward.due(n, -60) for n in known), per_step)
        self.assertEqual(round(1 / tcphone.FORWARD_ALL_EVERY), 20)
        clock.now += tcphone.FORWARD_ALL_EVERY
        self.assertTrue(forward.due(N1, -60))              # heard again with room: passed on

    def test_the_desks_are_told_whether_the_host_scans(self):
        clock = Clock()
        forward = tcphone.Forward(clock)
        forward.asked(1)
        forward.asked(2)
        self.assertEqual(forward.tell_listening([1, 2], False), [1, 2])
        self.assertEqual(forward.tell_listening([1, 2], False), [])      # no change: nothing
        self.assertEqual(forward.tell_listening([1, 2], True), [1, 2])   # the scan runs
        forward.asked(2)
        self.assertEqual(forward.tell_listening([1, 2], True), [2])      # after an ask: told again
        self.assertEqual(forward.tell_listening([1], False), [1])        # a desk borrowed it: no longer

    def test_the_host_scan_counts_never_names(self):
        heard = []
        scan = tcphone.HostScan(lambda n, rssi: heard.append((n, rssi)))
        scan.packet(legacy_report(service_data(N1), -58))
        scan.packet(extended_report(service_data(N2), -66))
        scan.packet(legacy_report(service_data(N1, bytes(16)), -58))
        self.assertEqual(heard, [(N1, -58), (N2, -66)])
        self.assertEqual(scan.heard, 2)


class DeskChannel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.desk = load('thinclient_desk_phone', RFS / 'usr/local/sbin/thinclient-desk')

    def test_asks_the_host_only_while_it_takes_numbers(self):
        clock, answers = Clock(), {'listen': False}
        asks = self.desk.PhoneAsks(call=lambda verb, args: dict(answers), clock=clock)
        self.assertIsNone(asks.due())
        answers['listen'] = True
        clock.now += self.desk.PHONE_LOOK_EVERY
        self.assertEqual(asks.due(), tchost.agent_message('phone', 'listen'))
        clock.now += self.desk.PHONE_LOOK_EVERY
        self.assertIsNone(asks.due())                       # again only every LISTEN_EVERY
        clock.now += tcphone.LISTEN_EVERY
        self.assertIsNotNone(asks.due())

    def test_the_hosts_numbers_go_to_profile_ctl(self):
        calls = []
        asks = self.desk.PhoneAsks(call=lambda verb, args: calls.append((verb, args)) or {})
        value = self.desk.host_phone(tchost.agent_message('phone', tcphone.desk_message(N1, -62)).strip())
        asks.from_host(value)
        threading.Thread(target=asks.run, daemon=True).start()
        deadline = time.monotonic() + 3
        while not calls and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(calls, [('phone-number', {'n': N1.hex(), 'rssi': -62})])
        asks.from_host(self.desk.host_phone(
            tchost.agent_message('phone', tcphone.host_listening_message(True)).strip()))
        deadline = time.monotonic() + 3
        while len(calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(calls[1], ('phone-host', {'listening': True}))
        self.assertIsNone(self.desk.host_phone(b'{"bluetooth": "busy"}'))


class ConsentHelper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helper = load('thinclient_consent_host_phone', RFS / 'usr/local/sbin/thinclient-consent-host')

    def test_only_their_own_fields_each_way(self):
        seen = []

        def call(verb, args):
            seen.append((verb, args))
            return {'result': 'note', 'note': 'n', 'number': N1.hex(), 'other': 'x'}
        got = self.helper.phone_answer({'type': 'phone-typed', 'characters': 'AB', 'browser': F, 'extra': 1}, call)
        self.assertEqual(seen, [('phone-typed', {'characters': 'AB', 'browser': F})])
        self.assertEqual(got, {'type': 'phone-typed', 'result': 'note', 'note': 'n', 'number': N1.hex()})

    def test_the_qr_message_carries_its_switch_only(self):
        seen = []

        def call(verb, args):
            seen.append((verb, args))
            return {'other': 'x'}
        got = self.helper.phone_answer({'type': 'phone-qr', 'on': True, 'extra': 1}, call)
        self.assertEqual(seen, [('phone-qr', {'on': True})])
        self.assertEqual(got, {'type': 'phone-qr'})

    def test_the_window_carries_quiet_and_the_press_no_field(self):
        seen = []

        def call(verb, args):
            seen.append((verb, args))
            return {'show': False, 'seconds_left': 0, 'place': '', 'quiet': True, 'other': 1}
        self.assertEqual(self.helper.phone_answer({'type': 'phone-window'}, call),
                         {'type': 'phone-window', 'show': False, 'seconds_left': 0, 'place': '', 'quiet': True})
        self.assertEqual(self.helper.phone_answer({'type': 'phone-wake', 'on': True}, call), {'type': 'phone-wake'})
        self.assertEqual(seen[-1], ('phone-wake', {}))

    def test_no_answer(self):
        def call(verb, args):
            raise OSError('not running')
        self.assertEqual(self.helper.phone_answer({'type': 'phone-offered'}, call),
                         {'type': 'phone-offered', 'unknown': True, 'listening': False})
        self.assertEqual(self.helper.phone_answer({'type': 'phone-window'}, call)['show'], False)
        self.assertIs(self.helper.phone_answer({'type': 'phone-window'}, call)['quiet'], False)   # no button
        self.assertEqual(self.helper.phone_answer({'type': 'phone-typed'}, call)['result'], 'failed')


class Settings(unittest.TestCase):
    def test_defaults_ranges_and_the_file(self):
        s = tcsettings.check({})
        self.assertEqual(s['phone_signin'], {'sign_in': False, 'unlock': False, 'minimum_signal': -75})
        for bad in ({'sign_in': 'yes'}, {'unlock': 1}, {'minimum_signal': -91}, {'minimum_signal': -49},
                    {'minimum_signal': True}):
            with self.assertRaises(tcsettings.SettingsError):
                tcsettings.check({'phone_signin': bad})
        text, group = tcsettings.files(s)['etc/thinclient/phone-signin.json']
        self.assertEqual(group, 'phone_signin')
        self.assertEqual(json.loads(text), s['phone_signin'])
        self.assertEqual(tcphone.DEFAULTS, tcsettings.DEFAULTS['phone_signin'])
        self.assertEqual(tcphone.SETTINGS, '/' + 'etc/thinclient/phone-signin.json')

    def test_left_out_of_the_signed_file_at_its_defaults(self):
        import thinclient
        out = thinclient.leave_out_defaults(tcsettings.check({}))
        self.assertNotIn('phone_signin', out)
        out = thinclient.leave_out_defaults(tcsettings.check({'phone_signin': {'sign_in': True}}))
        self.assertEqual(out['phone_signin'], {'sign_in': True})

    def test_the_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'phone-signin.json')
            Path(path).write_text('{"sign_in": true, "unlock": "yes", "minimum_signal": -95}', encoding='utf-8')
            self.assertEqual(tcphone.settings(path), {'sign_in': True, 'unlock': False, 'minimum_signal': -75})
            self.assertEqual(tcphone.settings(os.path.join(tmp, 'none.json')), tcphone.DEFAULTS)

    def test_the_15_seconds_are_not_a_setting(self):
        self.assertEqual(tcphone.CODE_SECONDS, 15)
        self.assertNotIn('seconds', json.dumps(tcsettings.DEFAULTS['phone_signin']))


@unittest.skipUnless(LINUX, 'Linux only (a sequenced-packet socket pair stands in for the controller)')
class HostListening(unittest.TestCase):
    """tcbt.Share with tcphone.HostScan: the host listens while no desk holds the controller, and stops (after a
    reset) while one does."""

    def setUp(self):
        self.ctl_host, self.ctl_chip = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.got, self.desks, self.lines, self.heard = [], {}, [], []
        self.refuse = set()
        self.stop = False

        def chip():                       # answers every command at once (status 0, or 1 for those refused)
            while not self.stop:
                try:
                    packet = self.ctl_chip.recv(300)
                except OSError:
                    return
                if not packet:
                    return
                self.got.append(packet)
                if packet[0] == tcbt.CMD:
                    status = 1 if packet[1:3] in self.refuse else 0
                    self.ctl_chip.send(bytes([tcbt.EVT, 0x0e, 4, 1]) + packet[1:3] + bytes([status]))

        threading.Thread(target=chip, daemon=True).start()

        def connect(desk):
            ours, theirs = socket.socketpair()
            self.desks[desk] = theirs
            return ours

        self.share = tcbt.Share(lambda: self.ctl_host, connect, self.lines.append,
                                scanner=tcphone.HostScan(lambda n, rssi: self.heard.append((n, rssi))))
        self.share.start()
        self.addCleanup(self.share.close)
        self.addCleanup(setattr, self, 'stop', True)

    def wait(self, cond, seconds=5.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if cond():
                return True
            time.sleep(0.02)
        return False

    def opcodes(self):
        return [struct.unpack_from('<H', p, 1)[0] for p in self.got if p[0] == tcbt.CMD]

    def test_listens_while_free_and_stops_while_a_desk_holds_it(self):
        self.assertTrue(self.share.ensure_controller())
        self.share.listen(True)
        self.assertTrue(self.wait(lambda: self.share.scanning))
        self.assertEqual(self.opcodes(), [0x0c03, 0x0c01, 0x2001, 0x2041, 0x2042])   # reset, then the extended scan
        self.ctl_chip.send(legacy_report(service_data(N1), -60))
        self.assertTrue(self.wait(lambda: self.heard == [(N1, -60)]))
        self.got.clear()
        self.share.give(1)                                   # a desk borrows it: reset first, no more listening
        self.assertTrue(self.wait(lambda: self.share.desk == 1))
        self.assertFalse(self.share.scanning)
        self.assertEqual(self.opcodes(), [0x0c03])
        packet = legacy_report(service_data(N2), -60)
        self.ctl_chip.send(packet)
        self.desks[1].settimeout(3)
        self.assertEqual(self.desks[1].recv(300), packet)    # to the desk only
        time.sleep(0.2)
        self.assertEqual(self.heard, [(N1, -60)])
        self.got.clear()
        self.share.take_back()                               # back: reset, and listening again
        self.assertTrue(self.wait(lambda: self.share.scanning and self.share.desk is None))
        self.assertEqual(self.opcodes()[:2], [0x0c03, 0x0c03])
        self.share.listen(False)
        self.assertTrue(self.wait(lambda: not self.share.scanning))
        for line in self.lines:
            self.assertNotIn(N1.hex(), line)
            self.assertNotIn(N2.hex(), line)

    def test_the_older_scan_commands_when_the_controller_refuses_the_extended_ones(self):
        self.refuse = {struct.pack('<H', tcphone.OP_LE_EXT_SCAN_PARAMS)}
        self.assertTrue(self.share.ensure_controller())
        self.share.listen(True)
        self.assertTrue(self.wait(lambda: self.share.scanning))
        ops = self.opcodes()
        self.assertIn(0x2041, ops)
        self.assertEqual(ops[-2:], [0x200b, 0x200c])
        self.assertNotIn(0x2042, ops)

    def test_not_listening_drops_as_before(self):
        self.assertTrue(self.share.ensure_controller())
        self.ctl_chip.send(legacy_report(service_data(N1), -60))
        self.assertTrue(self.wait(lambda: self.share.stats['dropped'] == 1))
        self.assertEqual(self.heard, [])
        self.assertEqual(self.opcodes(), [])


class LocalListening(unittest.TestCase):
    """tcphone.LocalListener on a fake management socket."""

    def test_a_real_controller_only(self):
        self.assertEqual(tcphone.own_controller([{'index': 0, 'virtual': True}, {'index': 2, 'virtual': False},
                                                 {'index': 1, 'virtual': False}])['index'], 1)
        self.assertIsNone(tcphone.own_controller([{'index': 0, 'virtual': True}]))

    def test_any_error_closes_the_socket_and_the_listener_goes_on(self):
        class Sock:
            closed = False

            def send(self, data):
                raise OSError('gone')

            def close(self):
                self.closed = True
        said, rounds = [], []
        listener = tcphone.LocalListener(lambda n, rssi: None, lambda: True, controllers=lambda: [],
                                         open_socket=Sock, log=said.append, monitor_file=os.devnull)
        sock = listener.sock = Sock()
        listener.handle, listener.powered = 7, True
        self.assertTrue(listener.listening())

        def round_():
            rounds.append(1)
            if len(rounds) == 1:
                raise RuntimeError("can't start new thread")   # from passing a number on, not the socket's
            listener.stop = True
        listener.round = round_
        listener.sleep = lambda s: None
        listener.run()                                       # returns only because it was stopped
        self.assertEqual(len(rounds), 2)                     # it went on after the error
        self.assertTrue(sock.closed)
        self.assertIsNone(listener.sock)
        self.assertFalse(listener.listening())               # the page shows no line meanwhile
        self.assertIn('the Bluetooth management socket: RuntimeError', said)

    @unittest.skipUnless(LINUX, 'Linux only (a sequenced-packet socket pair stands in for the kernel)')
    def test_adds_its_monitor_reads_reports_and_takes_it_away(self):
        ours, kernel = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        sent, heard, wanted = [], [], {'on': True}

        def answer():
            while True:
                try:
                    packet = kernel.recv(300)
                except OSError:
                    return
                if not packet:
                    return
                sent.append(packet)
                opcode = struct.unpack_from('<H', packet)[0]
                ret = b''
                if opcode == tcphone.MGMT_OP_ADD_ADV_PATTERNS_MONITOR:
                    ret = struct.pack('<H', 7)
                elif opcode == tcphone.MGMT_OP_READ_INFO:     # address, version, maker, supported, current (powered)
                    ret = bytes(6) + bytes([9]) + struct.pack('<HII', 0, 0xff, 0x01) + bytes(3 + 249 + 11)
                body = struct.pack('<HB', opcode, 0) + ret
                kernel.send(struct.pack('<HHH', tcphone.MGMT_EV_CMD_COMPLETE, 0, len(body)) + body)

        threading.Thread(target=answer, daemon=True).start()
        with tempfile.TemporaryDirectory() as tmp:
            listener = tcphone.LocalListener(lambda n, rssi: heard.append((n, rssi)), lambda: wanted['on'],
                                             controllers=lambda: [{'index': 0, 'name': 'hci0', 'virtual': False}],
                                             open_socket=lambda: ours, log=lambda t: None,
                                             monitor_file=os.path.join(tmp, 'monitor.json'), sleep=lambda s: None)
            self.assertFalse(listener.listening())
            listener.round()
            self.assertEqual(listener.handle, 7)
            self.assertEqual([struct.unpack_from('<H', p)[0] for p in sent],
                             [tcphone.MGMT_OP_READ_INFO, tcphone.MGMT_OP_ADD_ADV_PATTERNS_MONITOR])
            self.assertTrue(listener.listening())
            kernel.send(mgmt_found(service_data(N1), -64, monitor=True))
            listener.round()
            self.assertEqual(heard, [(N1, -64)])
            kernel.send(struct.pack('<HHHI', tcphone.MGMT_EV_NEW_SETTINGS, 0, 4, 0))   # switched off
            listener.round()
            self.assertFalse(listener.listening())
            kernel.send(struct.pack('<HHHI', tcphone.MGMT_EV_NEW_SETTINGS, 0, 4, 1))   # on again
            listener.round()
            self.assertTrue(listener.listening())
            wanted['on'] = False
            listener.round()
            self.assertIsNone(listener.sock)
            self.assertFalse(listener.listening())
            self.assertEqual(struct.unpack_from('<H', sent[-1])[0], tcphone.MGMT_OP_REMOVE_ADV_MONITOR)
            self.assertFalse(os.path.exists(os.path.join(tmp, 'monitor.json')))


class Texts(unittest.TestCase):
    def test_part_a_shows_no_text_of_its_own(self):
        # The field and its words are the page part's; this part only answers with codes.
        source = (LIB / 'tcphone.py').read_text(encoding='utf-8')
        self.assertNotIn('TEXT_', source)


if __name__ == '__main__':
    unittest.main()
