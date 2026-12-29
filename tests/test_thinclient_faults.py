"""Fault reports of the thin client (P198; owner, 28 December 2026; docs/guides/fault-logs.md, the thin client's section).

tcfaults (the form, the queue, the limits, the answers, the codes of the logs), tctech (the ERP's tech.py, carried
unchanged), thinclient-faults (what it makes of the journal's lines and of the kiosk's helper), thinclient-consent-host
(what it passes on) and the consent extension's files are imported or read for real; the clock, the network, the key
and the ticket are faked. What needs a real PC (a page that really hangs, a crashed renderer, sway that stands still,
a click behind a box) is listed in the guide as not tried yet. Written with AI assistance (Claude)."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
EXTENSION = RFS / 'usr/share/thinclient/consent-extension'
sys.path.insert(0, str(LIB))

import tcfaults  # noqa: E402
import tctech  # noqa: E402

SERVER_TECH = ROOT / 'erpnext_drive_integrations' / 'fault_logs' / 'tech.py'
SERVER_EVENTS = ROOT / 'erpnext_drive_integrations' / 'fault_logs' / 'events.json'
EVENTS_COPY = ROOT / 'tests' / 'fixtures' / 'fault_logs_events.json'
TECH_SHA256 = 'f7e30fad7e67288469e18a012fb23ece0cd57c24b02073b42e4511e8a6a957e1'   # p198/v4 5daa18ec4
ORIGIN = 'https://erp.example.com'
NAME = 'tc-office-1'
OPENSSL = shutil.which('openssl')
# Planted where a careless sender would let them through: none may leave the PC.
PRIVATE = ('hunter2-password', 'sk_live_secretkey', 'person@example.org', 'https://private.example.net/doc',
           'Quarterly-Salaries.xlsx', 'Payroll of December', 'Jane Example', '192.0.2.25')


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Clock:
    def __init__(self, now=1_800_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


class Net:
    """The ERP: answers in turn ((status, code)), and keeps every body it was sent."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.bodies = []

    def __call__(self, origin, body):
        self.bodies.append((origin, json.loads(body)))
        return self.answers.pop(0) if self.answers else (200, 'ok')

    def reports(self):
        return [json.loads(b['report']) for _, b in self.bodies]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.wall, self.mono = Clock(), Clock(5000.0)
        self.net = Net()
        self.mode = 'work'

    def faults(self, sign=True, ticket=None, store=None, **kw):
        signer = (lambda data: {'key': 'a' * 64, 'signature': 'b' * 128}) if sign else (lambda data: None)
        return tcfaults.Faults(str(store or self.dir / 'reports.json'), '20261229-abc1234', lambda: ORIGIN, lambda: NAME,
                               mode=lambda: self.mode, memory=lambda: {'total_mb': 4000, 'free_mb': 1200, 'app_mb': 700},
                               sign=signer, ticket=ticket or (lambda: None), post_fn=self.net, clock=self.wall,
                               mono=self.mono, uptime=lambda: 321.4, **kw)

    def drain(self, f, most=40):
        for _ in range(most):
            if not f.waiting:
                return
            if f.send_one() > 0:
                return


class TheCopies(unittest.TestCase):
    def test_tech_is_the_erps_file_unchanged(self):
        data = (LIB / 'tctech.py').read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), TECH_SHA256)
        if SERVER_TECH.exists():     # on a branch that carries the ERP's side
            self.assertEqual(data, SERVER_TECH.read_bytes())

    def test_every_code_we_send_is_one_the_erp_knows(self):
        events = json.loads(EVENTS_COPY.read_text(encoding='utf-8'))['events']
        if SERVER_EVENTS.exists():
            self.assertEqual(events, json.loads(SERVER_EVENTS.read_text(encoding='utf-8'))['events'])
        self.assertLessEqual(set(tcfaults.EVENTS), set(events))
        self.assertNotIn('personal_started', tcfaults.EVENTS)
        self.assertNotIn('personal_ended', tcfaults.EVENTS)

    def test_the_form_is_the_guides(self):
        self.assertEqual(len(tcfaults.KINDS), 12)
        self.assertIn('box_waits', tcfaults.KINDS)
        self.assertEqual(tcfaults.ALLOWED, {'serious': (6, 30), 'other': (6, 30), 'website': (2, 6)})
        self.assertEqual((tcfaults.KEPT, tcfaults.WEEK, tcfaults.AGAIN), (20, 7 * 86400, 600))
        self.assertEqual(tcfaults.TRIES, (60, 300, 900, 3600))
        self.assertEqual(tcfaults.CALL, '/api/method/erpnext_drive_integrations.fault_logs.api.report')


class Report(Base):
    def test_a_report_in_the_erps_form(self):
        f = self.faults()
        f.note('signed_in')
        self.mono.now += 30
        f.happened('page_hung', 'desk')
        self.wall.now += 5
        self.drain(f)
        (origin, body), = self.net.bodies
        self.assertEqual(origin, ORIGIN)
        self.assertEqual(set(body), {'report', 'key', 'signature'})
        r = json.loads(body['report'])
        self.assertEqual(set(r) - {'mem', 'log', 'tech'},
                         {'v', 'id', 'client', 'name', 'version', 'at', 'now', 'kind', 'part', 'mode', 'again', 'up_s'})
        self.assertEqual((r['v'], r['client'], r['name'], r['kind'], r['part'], r['mode']), (1, 'thin', NAME, 'page_hung',
                                                                                              'desk', 'work'))
        self.assertRegex(r['id'], r'^[0-9a-f]{32}$')
        self.assertEqual(r['log'], [{'s': 30, 'e': 'signed_in'}])
        self.assertEqual(r['up_s'], 321)
        self.assertEqual(r['mem'], {'total_mb': 4000, 'free_mb': 1200, 'app_mb': 700})
        self.assertRegex(r['at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')
        self.assertLessEqual(len(body['report'].encode()), 32 * 1024)
        self.assertFalse(f.waiting)

    @unittest.skipUnless(OPENSSL, 'openssl (the image has it; CI has it)')
    def test_the_signature_is_over_the_three_lines(self):
        import tcproof
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        key = str(self.dir / 'k' / 'session-key.pem')
        public, _ = tcproof.ensure_key(key)
        state = str(self.dir / 'session-key.json')
        tcproof.write_state(key, public, 'tpm', state)
        f = self.faults(sign=False)
        f.sign = lambda data: tcproof.sign_with_session_key(data, state)
        f.happened('screen_frozen', 'screen')
        self.drain(f)
        body = self.net.bodies[0][1]
        self.assertEqual(body['key'], public)
        text = '\n'.join(('pc-fault-v1', ORIGIN, hashlib.sha256(body['report'].encode('utf-8')).hexdigest())).encode()
        self.assertEqual(text, tcfaults.signed_text(ORIGIN, body['report']))
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(bytes.fromhex(body['signature']), text)

    def test_without_a_key_the_work_ticket_goes_and_no_technical_line(self):
        f = self.faults(sign=False, ticket=lambda: {'ticket': 'T.icket', 'device': NAME})
        f.tech('kernel', 'BUG: soft lockup - CPU#1 stuck for 23s! [chrome:1234]')
        f.happened('page_crashed', 'desk')
        self.drain(f)
        body = self.net.bodies[0][1]
        self.assertEqual(set(body), {'report', 'ticket'})
        self.assertNotIn('tech', json.loads(body['report']))

    def test_a_ticket_of_another_name_or_none_keeps_it_waiting(self):
        for ticket in (lambda: None, lambda: {'ticket': 'T', 'device': 'other-pc'}):
            f = self.faults(sign=False, ticket=ticket, store=self.dir / f'{id(ticket)}.json')
            f.happened('page_crashed', 'desk')
            self.assertEqual(f.send_one(), 60)
            self.assertEqual(f.waiting, 1)
        self.assertEqual(self.net.bodies, [])

    def test_no_name_or_site_yet_keeps_it_waiting(self):
        f = self.faults()
        f.name = lambda: ''
        f.happened('page_crashed', 'desk')
        self.assertEqual(f.send_one(), 60)
        f.name, f.origin = (lambda: NAME), (lambda: '')
        self.assertEqual(f.send_one(), 300)
        self.assertEqual(self.net.bodies, [])

    def test_nothing_private_leaves_the_pc(self):
        f = self.faults()
        for secret in PRIVATE:
            f.note(secret, 7)                                          # an unknown code: "other", no number
            f.tech('kernel', f'Out of memory: Killed process 12 ({secret})')
            f.tech('kernel', secret)
            f.tech('browser', f'[1:2:ERROR:hang_watcher.cc(1)] Hang detected. {secret}')
            f.tech('window', f'00:00:01.000 [ERROR] [wlr] [backend/drm/atomic.c:1] Atomic commit failed: {secret}')
        f.tech('kernel', 'usb 1-2: USB disconnect, device number 4')            # a known sentence goes
        self.assertIsNone(f.happened('page_hung', 'desk; ' + PRIVATE[0]))       # not a part: nothing kept
        f.happened('page_hung', 'desk', version=PRIVATE[5])                      # not a version: ours instead
        self.drain(f)
        sent = json.dumps([b for _, b in self.net.bodies])
        for secret in PRIVATE:
            self.assertNotIn(secret, sent)
            self.assertNotIn(secret.lower(), sent.lower())
        r, = self.net.reports()
        self.assertEqual(r['version'], '20261229-abc1234')
        self.assertEqual(r['tech'], [{'s': 0, 'f': 'kernel', 't': 'usb 1-2: USB disconnect, device number 4'}])
        self.assertEqual({e['e'] for e in r['log']}, {'other'})
        self.assertTrue(all('n' not in e for e in r['log']))

    def test_the_kiosks_words_only_in_their_form(self):
        self.assertEqual(tcfaults.from_kiosk({'what': 'hung', 'part': 'editor', 'url': PRIVATE[3]}),
                         {'what': 'hung', 'part': 'editor'})
        self.assertEqual(tcfaults.from_kiosk({'what': 'sign_in', 'n': 400, 'title': PRIVATE[5]}),
                         {'what': 'sign_in', 'n': 400})
        self.assertEqual(tcfaults.from_kiosk({'what': 'box', 'open': True, 'text': PRIVATE[6]}),
                         {'what': 'box', 'open': True})
        for bad in ({'what': 'hung', 'part': 'browser'}, {'what': 'hung'}, {'what': 'say', 'text': 'x'},
                    {'what': 'box', 'open': 'yes'}, [], None, {'what': 'sign_in', 'n': 'x'}):
            got = tcfaults.from_kiosk(bad)
            self.assertTrue(got is None or got == {'what': 'sign_in'}, bad)

    def test_a_report_over_32_kb_loses_its_oldest_codes_first(self):
        f = self.faults()
        f.happened('page_crashed', 'desk')
        f.queue[0]['log'] = [{'s': 600 - i % 600, 'e': 'usb_plugged', 'n': 10 ** 9} for i in range(2000)]
        text = f.text(f.queue[0], self.wall.now, NAME)
        self.assertLessEqual(len(text.encode()), 32 * 1024)
        log = json.loads(text)['log']
        self.assertTrue(log)
        self.assertEqual(log[-1], f.queue[0]['log'][-1])    # the newest stay


class Personal(Base):
    def test_only_that_it_hung(self):
        self.mode = 'personal'
        f = self.faults()
        f.happened('page_crashed', 'desk')
        f.happened('program_crashed', 'program')
        f.happened('screen_frozen', 'screen')
        self.drain(f)
        r, = self.net.reports()
        self.assertEqual((r['kind'], r['part'], r['mode'], r['up_s']), ('screen_frozen', 'browser', 'personal', 0))
        self.assertFalse({'mem', 'log', 'tech'} & set(r))

    def test_nothing_from_before_its_end_goes_with_a_later_report(self):
        f = self.faults()
        f.note('usb_plugged')
        f.tech('kernel', 'usb 1-2: USB disconnect, device number 4')
        f.personal(True)
        f.note('signed_in')                      # while it runs: nothing is noted
        f.tech('kernel', 'usb 1-3: USB disconnect, device number 5')
        self.mode = 'personal'
        f.happened('page_hung', 'desk')
        f.personal(False)
        self.mode = 'work'
        self.mono.now += 20
        f.note('woke')
        f.happened('page_crashed', 'desk')
        self.drain(f)
        hung, crashed = sorted(self.net.reports(), key=lambda r: r['kind'] != 'page_hung')
        self.assertEqual(hung['mode'], 'personal')
        self.assertFalse({'log', 'tech', 'mem'} & set(hung))
        self.assertEqual(crashed['log'], [{'s': 0, 'e': 'woke'}])
        self.assertNotIn('tech', crashed)
        sent = json.dumps([b for _, b in self.net.bodies])
        self.assertNotIn('personal_', sent)


class Limits(Base):
    def test_the_same_kind_and_part_once_in_ten_minutes(self):
        f = self.faults()
        first = f.happened('page_hung', 'desk')
        self.mono.now += 60
        self.assertEqual(f.happened('page_hung', 'desk'), first)
        self.assertEqual(f.waiting, 1)
        self.assertEqual(f.queue[0]['again'], 1)
        f.happened('page_hung', 'editor')                   # another part: its own report
        self.assertEqual(f.waiting, 2)
        self.mono.now += 600
        f.happened('page_hung', 'desk')
        self.assertEqual(f.waiting, 3)

    def test_again_counts_what_came_after_the_last_one_went(self):
        f = self.faults()
        f.happened('page_hung', 'desk')
        self.drain(f)
        self.mono.now += 30
        f.happened('page_hung', 'desk')
        f.happened('page_hung', 'desk')
        self.mono.now += 600
        f.happened('page_hung', 'desk')
        self.assertEqual(f.queue[-1]['again'], 2)

    def test_a_frozen_screen_goes_while_a_website_hangs_all_day_and_another_is_refused(self):
        f = self.faults()
        for i in range(8):
            self.mono.now += 700
            f.happened('page_crashed', 'browser')       # a website: 2 an hour, 6 a day
        self.drain(f)
        self.assertEqual(len(self.net.bodies), 2)
        self.net.answers = [(429, 'too_many')]
        f.happened('helper_crashed', 'program')
        self.assertEqual(f.send_one(), 0)               # refused for now: held an hour, the next may go
        f.happened('screen_frozen', 'screen')
        self.assertEqual(f.send_one(), 0)
        self.assertEqual([r['kind'] for r in self.net.reports()[2:]], ['helper_crashed', 'screen_frozen'])
        self.assertGreater(f.send_one(), 0)             # the rest wait: six websites for their hour, one held
        self.assertEqual(f.waiting, 7)

    def test_twenty_wait_at_most_the_serious_ones_last_to_go(self):
        f = self.faults()
        f.happened('screen_frozen', 'screen')
        for i in range(25):
            self.mono.now += 700
            f.happened('page_crashed', 'browser' if i % 2 else 'desk')
        self.assertEqual(f.waiting, 20)
        parts = [r['part'] for r in f.queue]
        self.assertIn('screen', parts)
        self.assertEqual((parts.count('desk'), parts.count('browser')), (13, 6))   # the websites went first

    def test_a_week_old_report_is_dropped(self):
        f = self.faults()
        f.happened('page_crashed', 'desk')
        self.wall.now += 7 * 86400 + 1
        f.send_one()
        self.assertEqual((f.waiting, self.net.bodies), (0, []))


class Answers(Base):
    def test_kept_without_a_network_and_sent_once_later(self):
        self.net.answers = [(0, ''), (503, 'not_available'), (502, '')]
        f = self.faults()
        f.happened('program_crashed', 'program')
        self.assertEqual([f.send_one() for _ in range(3)], [60, 300, 900])
        self.assertEqual(f.waiting, 1)
        again = self.faults()                              # the next start finds it on the stick
        self.assertEqual(again.waiting, 1)
        self.assertEqual(again.send_one(), 0)
        ids = {r['id'] for r in self.net.reports()}
        self.assertEqual(len(ids), 1)                     # the same report each time: the ERP keeps it once
        self.assertEqual(again.waiting, 0)
        self.assertEqual(again.send_one(), 3600)

    def test_the_erps_answers(self):
        for answer, kept, wait in (((400, 'bad_request'), 0, 0), ((400, 'too_big'), 0, 0), ((400, 'too_old'), 0, 0),
                                   ((404, 'off'), 0, 0), ((403, 'not_known'), 1, 3600), ((200, ''), 1, 60),
                                   ((200, 'ok'), 0, 0)):
            self.net = Net(answer)
            f = self.faults(store=self.dir / f'{answer[0]}{answer[1]}.json')
            f.happened('page_crashed', 'desk')
            self.assertEqual((f.send_one(), f.waiting), (wait, kept), answer)

    def test_soon_after_the_key_counts(self):
        f = self.faults()
        f.tries = 3
        f.soon()
        self.assertTrue(f.wake.is_set())
        self.assertEqual(f.tries, 0)

    def test_a_sent_one_counts_for_its_class(self):
        f = self.faults()
        for i in range(6):
            self.mono.now += 700
            f.happened('helper_crashed', 'program')
        self.drain(f)
        self.mono.now += 700
        f.happened('helper_crashed', 'program')
        self.assertGreater(f.send_one(), 0)               # 6 an hour: the seventh waits
        self.assertEqual(len(self.net.bodies), 6)


class Codes(unittest.TestCase):
    def test_kernel(self):
        self.assertEqual(tcfaults.kernel_line('oom-kill:constraint=CONSTRAINT_MEMCG,nodemask=(null),cpuset=/,'
                                              'mems_allowed=0,oom_memcg=/system.slice/thinclient-web.service,'
                                              'task_memcg=/system.slice/thinclient-web.service,task=chrome,pid=9,uid=999'),
                         ('memory_killed', ('out_of_memory', 'browser')))
        self.assertEqual(tcfaults.kernel_line('oom-kill:constraint=CONSTRAINT_NONE,task_memcg=/system.slice/'
                                              'thinclient-kiosk.service,task=chrome,pid=9,uid=1000')[1],
                         ('out_of_memory', 'desk'))
        self.assertEqual(tcfaults.kernel_line('oom-kill:constraint=CONSTRAINT_NONE,task_memcg=/system.slice/'
                                              'thinclient-personal.service,task=chrome,pid=9,uid=1002'),
                         ('memory_killed', None))          # Personal's: only that it hung may go
        self.assertEqual(tcfaults.kernel_line('i915 0000:00:02.0: [drm] GPU HANG: ecode 12:1:85dffffb, in chrome [1]'),
                         ('graphics_hang', ('graphics_crashed', 'graphics')))
        self.assertEqual(tcfaults.kernel_line('usb 1-2: new high-speed USB device number 5 using xhci_hcd'),
                         ('usb_plugged', None))
        self.assertEqual(tcfaults.kernel_line('PM: suspend exit'), ('woke', None))
        self.assertEqual(tcfaults.kernel_line('SQUASHFS error: xz decompression failed, data probably corrupt'),
                         ('disk_error', None))
        self.assertEqual(tcfaults.kernel_line('random words'), (None, None))

    def test_browser(self):
        self.assertEqual(tcfaults.browser_line('thinclient-kiosk-browser: ended 139'),
                         ('program_ended', 139, ('program_crashed', 'program')))
        self.assertEqual(tcfaults.browser_line('thinclient-kiosk-browser: ended 0'), ('program_ended', 0, None))
        self.assertEqual(tcfaults.browser_line('[1:1:1229/101010.1:ERROR:gpu_process_host.cc(1)] GPU process exited '
                                               'unexpectedly: exit_code=139')[2], ('graphics_crashed', 'graphics'))
        self.assertEqual(tcfaults.browser_line('[1:1:ERROR:x.cc(1)] Network service crashed or was terminated, '
                                               'restarting service.')[2], ('helper_crashed', 'program'))
        self.assertEqual(tcfaults.browser_line('00:00:01.000 [INFO] [sway/output.c:1] Output HDMI-A-1 added')[0],
                         'display_changed')

    def test_systemd(self):
        exited = tcfaults.systemd_line('thinclient-kiosk.service: Main process exited, code=dumped, status=11/SEGV')
        self.assertEqual(exited, ('exited', 'thinclient-kiosk.service', ('dumped', 11)))
        self.assertEqual(tcfaults.unit_fault(exited), ('program_crashed', 'screen'))
        for text in ('thinclient-kiosk.service: Main process exited, code=killed, status=15/TERM',
                     'thinclient-kiosk.service: Main process exited, code=exited, status=0/SUCCESS',
                     'thinclient-web.service: Main process exited, code=killed, status=9/KILL',
                     'thinclient-web.service: Main process exited, code=exited, status=0/SUCCESS',
                     "thinclient-printers.service: Failed with result 'exit-code'."):
            self.assertIsNone(tcfaults.unit_fault(tcfaults.systemd_line(text)), text)
        self.assertEqual(tcfaults.unit_fault(tcfaults.systemd_line(
            'thinclient-web.service: Main process exited, code=exited, status=21/n/a')), ('program_crashed', 'browser'))
        self.assertEqual(tcfaults.unit_fault(tcfaults.systemd_line(
            "thinclient-tailscaled.service: Failed with result 'core-dump'.")), ('helper_crashed', 'node'))
        self.assertEqual(tcfaults.unit_fault(tcfaults.systemd_line(
            "thinclient-web-ctl.service: Failed with result 'exit-code'.")), ('helper_crashed', 'program'))
        self.assertNotIn('thinclient-faults.service', tcfaults.HELPERS)   # the reporting itself is never reported
        self.assertEqual(tcfaults.systemd_line('Stopping thinclient-kiosk.service - Thin client kiosk...'),
                         ('stopping', 'thinclient-kiosk.service', None))


class Watches(unittest.TestCase):
    def test_sway_that_stands_still(self):
        s = tcfaults.Stalls()
        for t in range(0, 30, 5):
            s.tick(t)
            self.assertIsNone(s.sway(t, False))
        s.tick(30)
        self.assertEqual(s.sway(30, False), ('screen_frozen', 'screen'))
        s.tick(35)
        self.assertIsNone(s.sway(35, False))               # told once
        self.assertIsNone(s.sway(40, None))                # no sway (a restart): never frozen
        self.assertIsNone(s.sway(45, False))

    def test_a_sleep_starts_anew(self):
        s = tcfaults.Stalls()
        s.tick(0)
        s.sway(0, False)
        s.tick(600)                                         # the PC slept
        self.assertIsNone(s.sway(600, False))

    def test_the_desks_beat(self):
        s = tcfaults.Stalls()
        s.beat(0, 42)
        self.assertIsNone(s.beats(20, lambda pid: True, True))
        self.assertIsNone(s.beats(31, lambda pid: False, True))     # its helper is gone: a new browser, no freeze
        s.beat(40, 43)
        self.assertIsNone(s.beats(80, lambda pid: True, False))     # sway itself stands still: told as the screen
        self.assertEqual(s.beats(80, lambda pid: pid == 43, True), ('screen_frozen', 'desk'))
        self.assertIsNone(s.beats(90, lambda pid: True, True))

    def test_network_drops(self):
        d = tcfaults.Drops()
        self.assertEqual(d.route(0, True), ([], None))
        for i in range(4):
            self.assertEqual(d.route(10 * i + 1, False), (['network_lost'], None))
            self.assertEqual(d.route(10 * i + 5, True), (['network_back'], None))
        self.assertEqual(d.route(100, False), (['network_lost'], ('network_drops', 'network')))
        d.route(101, True)
        self.assertEqual(d.route(100 + 1800, False)[1], None)

    def test_a_box_that_waits(self):
        b = tcfaults.Box()
        b.opened(0)
        self.assertIsNone(b.clicked(299))
        self.assertFalse(b.watching(299))
        number = b.clicked(301)
        self.assertIsNotNone(number)
        b.closed()                                          # the click answered it
        self.assertFalse(b.still(number))
        b.opened(400)
        number = b.clicked(701)
        self.assertTrue(b.still(number))
        self.assertFalse(b.still(number))                  # once for each box
        self.assertIsNone(b.clicked(800))

    def test_buttons_only_of_devices_without_letter_keys(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        mouse = 1 << (tcfaults.BTN_LEFT % 64)
        for name, words in (('event0', f'{mouse:x} 0 0 0 0'), ('event1', f'{mouse:x} 0 0 0 {1 << 30:x}'),
                            ('event2', '0'), ('mouse0', f'{mouse:x} 0 0 0 0')):
            (root / name / 'device' / 'capabilities').mkdir(parents=True)
            (root / name / 'device' / 'capabilities' / 'key').write_text(words + '\n')
        self.assertEqual(tcfaults.pointer_devices(str(root), '/dev/input'), ['/dev/input/event0'])
        form = struct.Struct('llHHi')
        events = (form.pack(0, 0, 1, tcfaults.BTN_LEFT, 1) + form.pack(0, 0, 1, tcfaults.BTN_LEFT, 0)
                  + form.pack(0, 0, 1, 30, 1) + form.pack(0, 0, 2, 0, 5) + form.pack(0, 0, 1, tcfaults.BTN_TOUCH, 1))
        self.assertEqual(tcfaults.presses(events, form.size, form.unpack), 2)

    def test_the_start_before(self):
        before = {'version': '20261228-aaa', 'began': 100.0, 'seen': 400.0, 'up': False, 'offered': ''}
        self.assertEqual(tcfaults.after_start(before, '20261228-aaa'), [('start_failed', 'start', '20261228-aaa', 400.0)])
        self.assertEqual(tcfaults.after_start(dict(before, seen=200.0), '20261228-aaa'), [])     # switched off early
        self.assertEqual(tcfaults.after_start(dict(before, up=True), '20261228-aaa'), [])
        offered = dict(before, up=True, offered='20261229-bbb')
        self.assertEqual(tcfaults.after_start(offered, '20261228-aaa'), [('update_failed', 'update', '20261228-aaa', 400.0)])
        self.assertEqual(tcfaults.after_start(offered, '20261229-bbb'), [])                     # it came up
        self.assertEqual(tcfaults.after_start(offered, '20261228-aaa', told=['20261229-bbb']), [])
        self.assertEqual(tcfaults.after_start({}, 'x'), [])
        self.assertEqual(tcfaults.after_start(None, 'x'), [])

    def test_default_route(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        head = 'Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\tMTU\tWindow\tIRTT\n'
        (d / 'route').write_text(head + 'enp1s0\t00000000\t0102A8C0\t0003\t0\t0\t100\t00000000\t0\t0\t0\n')
        (d / 'none').write_text(head + 'enp1s0\t0002A8C0\t00000000\t0001\t0\t0\t100\t00FFFFFF\t0\t0\t0\n')
        self.assertTrue(tcfaults.default_route(str(d / 'route'), str(d / 'x')))
        self.assertFalse(tcfaults.default_route(str(d / 'none'), str(d / 'x')))


class Service(unittest.TestCase):
    """thinclient-faults: what it makes of the journal's lines and of the kiosk helper's words."""

    def setUp(self):
        self.script = load('thinclient_faults', RFS / 'usr/local/sbin/thinclient-faults')
        self.made = []
        svc = self.script.Service.__new__(self.script.Service)
        svc.started, svc.stops = 1000.0, {}
        svc.stalls, svc.drops, svc.box = tcfaults.Stalls(), tcfaults.Drops(), tcfaults.Box()
        svc.mark = {'up': True}
        svc.faults = mock.Mock()
        svc.faults.happened.side_effect = lambda *a, **k: self.made.append(a)
        self.svc = svc
        patcher = mock.patch.object(self.script, 'system_stopping', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def line(self, text, mono, **fields):
        self.svc.entry(dict({'MESSAGE': text, '__MONOTONIC_TIMESTAMP': str(int(mono * 1e6)),
                             '__REALTIME_TIMESTAMP': str(int((1.8e9 + mono) * 1e6))}, **fields))

    def test_the_kiosk_browser_that_ended_by_itself(self):
        self.line('thinclient-kiosk-browser: ended 139', 1001, _SYSTEMD_UNIT=tcfaults.KIOSK)
        self.assertEqual(self.made, [('program_crashed', 'program')])

    def test_a_stop_that_was_asked_for_is_no_fault(self):
        self.line('Stopping thinclient-kiosk.service - Thin client kiosk...', 1001, _PID='1')
        self.line('thinclient-kiosk-browser: ended 143', 1002, _SYSTEMD_UNIT=tcfaults.KIOSK)
        self.assertEqual(self.made, [])

    def test_a_line_from_before_the_service_started_is_a_code_only(self):
        self.line('thinclient-kiosk-browser: ended 139', 999, _SYSTEMD_UNIT=tcfaults.KIOSK)
        self.assertEqual(self.made, [])
        self.svc.faults.note.assert_called_with('program_ended', 139, at=999.0)

    def test_memory_and_helpers(self):
        self.line('oom-kill:constraint=CONSTRAINT_NONE,task_memcg=/system.slice/thinclient-kiosk.service,task=chrome,'
                  'pid=1,uid=1000', 1001, _TRANSPORT='kernel')
        self.line("thinclient-tailscaled.service: Failed with result 'signal'.", 1002, _PID='1')
        self.assertEqual(self.made, [('out_of_memory', 'desk'), ('helper_crashed', 'node')])

    def test_the_web_apps_lines_never_say_the_kiosk_ended(self):
        self.line('thinclient-kiosk-browser: ended 139', 1001, _SYSTEMD_UNIT=tcfaults.WEB)
        self.assertEqual(self.made, [])

    def test_the_kiosk_helpers_words(self):
        self.svc.up = mock.Mock()
        self.svc.kiosk({'what': 'beat'}, 77)
        self.svc.up.assert_called_once()
        self.assertEqual(self.svc.stalls.beat_pid, 77)
        self.svc.kiosk({'what': 'hung', 'part': 'editor'}, 77)
        self.svc.kiosk({'what': 'crashed', 'part': 'desk'}, 77)
        self.svc.kiosk({'what': 'sign_in', 'n': 400}, 77)
        self.assertEqual(self.made, [('page_hung', 'editor'), ('page_crashed', 'desk'), ('sign_in_failed', 'sign_in')])
        self.svc.kiosk({'what': 'box', 'open': True}, 77)
        self.assertIsNotNone(self.svc.box.since)
        self.svc.kiosk({'what': 'box', 'open': False}, 77)
        self.assertIsNone(self.svc.box.since)


class Wiring(unittest.TestCase):
    def test_the_consent_host_passes_only_the_fixed_words(self):
        host = load('thinclient_consent_host_faults', RFS / 'usr/local/sbin/thinclient-consent-host')
        sent = []

        class Conn:
            def __init__(self, *a):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def settimeout(self, s):
                pass

            def connect(self, path):
                sent.append(path)

            def sendall(self, data):
                sent.append(json.loads(data))

        with mock.patch.object(host.socket, 'socket', Conn):
            self.assertTrue(host.fault_tell({'type': 'fault', 'what': 'hung', 'part': 'desk', 'url': PRIVATE[3]}))
            self.assertFalse(host.fault_tell({'type': 'fault', 'what': 'tell', 'text': PRIVATE[0]}))
            host.box_tell({'open': True, 'kind': 'alert', 'place': 'desk'}, call=lambda verb, a: None)
        self.assertEqual(sent, [host.FAULTS_SOCK, {'what': 'hung', 'part': 'desk'}, host.FAULTS_SOCK,
                                {'what': 'box', 'open': True}])

    def test_the_extension_asks_its_pages(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        alive = [c for c in manifest['content_scripts'] if 'alive.js' in c['js']]
        self.assertEqual(len(alive), 1)
        self.assertTrue(alive[0]['all_frames'])
        self.assertNotIn('world', alive[0])                 # the extension's own world: the page cannot answer for it
        script = (EXTENSION / 'alive.js').read_text(encoding='utf-8')
        self.assertIn("msg.type !== 'tc-alive'", script)
        background = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        for word in ("what: 'beat'", "what: 'hung'", "what: 'back'", "what: 'crashed'", "what: 'sign_in'",
                     'FAULT_HUNG = 15000', 'FAULT_EVERY = 5000', 'boxed.has(doc.tabId)',
                     '  faultMoved(e.tabId, e.frameId);', 'faultTabGone(tabId);'):
            self.assertIn(word, background)
        # one listener each for a commit and a closed tab: the older tests' fakes keep only the last one
        self.assertEqual(background.count('webNavigation.onCommitted.addListener'), 1)
        self.assertEqual(background.count('tabs.onRemoved.addListener'), 1)
        told = background[background.index('function faultTell'):]
        self.assertNotIn('url:', told.split('\n', 1)[0])

    def test_the_service_is_in_the_image(self):
        unit = (RFS / 'etc/systemd/system/thinclient-faults.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-faults serve', unit)
        self.assertIn('ConditionKernelCommandLine=!tc_mode=install', unit)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('in_root systemctl enable thinclient-faults.service', customize)
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-faults"', customize)
        sway = (RFS / 'usr/share/thinclient/sway/config').read_text(encoding='utf-8')
        self.assertIn('echo "thinclient-kiosk-browser: ended $?"', sway)
        self.assertTrue(tcfaults.BROWSER_ENDED.match('thinclient-kiosk-browser: ended 0'))


if __name__ == '__main__':
    unittest.main()
