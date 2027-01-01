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
import subprocess
import sys
import socket
import tempfile
import threading
import time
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

    def faults(self, sign=True, ticket=None, store=None, synced=lambda: True, **kw):
        signer = (lambda data: {'key': 'a' * 64, 'signature': 'b' * 128}) if sign else (lambda data: None)
        return tcfaults.Faults(str(store or self.dir / 'reports.json'), '20261229-abc1234', lambda: ORIGIN, lambda: NAME,
                               mode=lambda: self.mode, memory=lambda: {'total_mb': 4000, 'free_mb': 1200, 'app_mb': 700},
                               sign=signer, ticket=ticket or (lambda: None), post_fn=self.net, clock=self.wall,
                               mono=self.mono, uptime=lambda: 321.4, synced=synced, **kw)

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
            f.happened(('page_crashed', 'page_hung')[i % 2], 'browser')   # a website: 2 an hour, 6 a day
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
        for i in range(25):       # five parts, two kinds: no kind and part over its five places
            self.mono.now += 700
            f.happened(('page_crashed', 'page_hung')[(i // 5) % 2], ('browser', 'desk', 'editor', 'start', 'sign_in')[i % 5])
        self.assertEqual(f.waiting, 20)
        parts = [r['part'] for r in f.queue]
        self.assertIn('screen', parts)
        self.assertEqual(parts.count('browser'), 0)     # the websites went first (5), then the oldest other one
        self.assertEqual(parts.count('desk'), 4)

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
            f.happened('helper_crashed', ('program', 'node')[i % 2])
        self.drain(f)
        self.mono.now += 700
        f.happened('helper_crashed', 'node')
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
        svc.cursor, svc.second, svc.lines, svc.mode, svc.later = None, 0, 0, 'work', []
        svc.lock, svc.word_at = threading.Lock(), None
        svc.faults = mock.Mock()
        svc.faults.happened.side_effect = lambda *a, **k: self.made.append(a)
        svc.reports = mock.Mock()      # P107: "Report error" (tests/test_thinclient_report_error.py)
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

    def test_a_desk_that_does_not_answer_is_never_a_waiting_box(self):
        # Join of the freeze and the fault reports: the net's silence (a box of kind "other") is the fault reports'
        # "hung"; its "open" never starts box_waits, whether the raise is off (noted only) or on. Its "closed" may go.
        host = load('thinclient_consent_host_faults_other', RFS / 'usr/local/sbin/thinclient-consent-host')
        for raise_on in (False, True):
            with self.subTest(NET_RAISE=raise_on), mock.patch.object(host.tcbox, 'NET_RAISE', raise_on), \
                    mock.patch.object(host, 'fault_tell') as told:
                calls = []
                self.assertTrue(host.box_tell({'open': True, 'kind': 'other', 'place': 'desk'},
                                              call=lambda verb, a: calls.append((verb, a))))
                self.assertTrue(host.box_tell({'open': False}, call=lambda verb, a: calls.append((verb, a))))
                self.assertEqual([c.args[0] for c in told.call_args_list], [{'what': 'box', 'open': False}])
                self.assertEqual([a['open'] for _verb, a in calls], [True, False])   # thinclient-web-ctl still told
                self.assertEqual(calls[0][1]['kind'], 'other')
                told.reset_mock()
                host.box_tell({'open': True, 'kind': 'confirm', 'place': 'desk'}, call=lambda verb, a: None)
                self.assertEqual([c.args[0] for c in told.call_args_list], [{'what': 'box', 'open': True}])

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


class Review(Base):
    """The review of 0e58c080f (the Windows client's window), each point."""

    def test_personal_is_cut_off_by_time_not_by_the_round(self):
        f = self.faults()
        f.note('usb_plugged')
        f.personal(True, at=self.mono.now)
        self.mono.now += 100
        ended = self.mono.now
        f.personal(False, at=ended)
        # a line of Personal's time read late, after its end: refused in every road
        f.note('usb_plugged', at=ended - 50)
        f.tech('kernel', 'usb 1-2: USB disconnect, device number 4', at=ended - 50)
        self.assertIsNone(f.happened('page_crashed', 'desk', at_mono=ended - 50))
        self.assertIsNone(f.happened('page_crashed', 'desk', at_mono=ended - 200))     # before it began, too
        self.mono.now += 5
        f.happened('page_crashed', 'desk')
        self.drain(f)
        r, = self.net.reports()
        self.assertNotIn('log', r)
        self.assertNotIn('tech', r)

    def test_not_known_yet_is_quiet_and_its_end_cuts(self):
        f = self.faults()
        f.personal(None)                         # the service's start: no answer of thinclient-profile-ctl yet
        f.note('usb_plugged')
        f.happened('page_crashed', 'desk')       # not a hang: not while it is not known
        f.happened('screen_frozen', 'screen')    # a hang: only that it hung
        first = self.mono.now
        f.personal(False, at=first)              # the first answer: Work or nobody
        f.note('woke', at=first - 1)             # read late, from before the answer: refused
        self.mono.now += 1
        f.note('signed_in')
        f.happened('page_crashed', 'desk')
        self.drain(f)
        frozen, crashed = self.net.reports()
        self.assertEqual((frozen['kind'], frozen['part'], frozen['mode']), ('screen_frozen', 'browser', 'personal'))
        self.assertEqual(crashed['log'], [{'s': 0, 'e': 'signed_in'}])

    def test_a_repeat_is_written_at_most_once_a_minute(self):
        writes = []
        f = self.faults(write=lambda path, text: writes.append(text))
        f.happened('page_hung', 'desk')
        for _ in range(1000):
            f.happened('page_hung', 'desk')
        self.assertEqual(len(writes), 1)
        self.assertEqual(f.queue[0]['again'], 1000)
        f.save_late()
        self.assertEqual(len(writes), 1)
        self.mono.now += 61
        f.save_late()
        self.assertEqual(len(writes), 2)
        self.assertEqual(json.loads(writes[-1])['queue'][0]['again'], 1000)

    def test_a_broken_file_is_an_empty_start(self):
        good = self.faults(store=self.dir / 'good.json')
        good.happened('page_hung', 'desk')
        report = dict(good.queue[0])
        for i, text in enumerate(('[]', '{"queue": "x"}', '{"queue": [1, 2]}', '{"sent": 5}', '{"queue": {"a": 1}}',
                                  '{"queue": [null], "sent": [[1]]}', 'not json', '{"sent": [["serious", "x"]]}')):
            path = self.dir / f'broken{i}.json'
            path.write_text(text, encoding='utf-8')
            f = self.faults(store=path)
            self.assertEqual((f.queue, f.sent), ([], []), text)
        planted = dict(report, extra=PRIVATE[0], name=PRIVATE[6], log=[{'s': 1, 'e': 'woke', 'x': PRIVATE[2]}],
                       tech=[{'s': 1, 'f': 'kernel', 't': PRIVATE[3]}], mem={'total_mb': 1, 'who': PRIVATE[6]})
        path = self.dir / 'planted.json'
        path.write_text(json.dumps({'queue': [planted, dict(report, kind='nonsense')]}), encoding='utf-8')
        f = self.faults(store=path)
        self.assertEqual(len(f.queue), 1)
        self.assertEqual(f.queue[0]['log'], [{'s': 1, 'e': 'woke'}])
        self.assertNotIn('tech', f.queue[0])
        self.drain(f)
        sent = json.dumps(self.net.bodies)
        for secret in PRIVATE:
            self.assertNotIn(secret, sent)

    def test_no_age_before_the_clock_is_set(self):
        unset = self.faults(synced=lambda: False)
        unset.happened('page_crashed', 'desk')
        self.wall.now += 30 * 86400                 # the clock jumped at its first sync
        unset.send_one()
        self.assertEqual(len(self.net.bodies), 1)    # sent, not dropped
        self.assertTrue(tcfaults.clock_synced(str(self.dir / 'none'), up=tcfaults.CLOCK_SETTLED))
        self.assertFalse(tcfaults.clock_synced(str(self.dir / 'none'), up=10))
        (self.dir / 'synced').write_text('')
        self.assertTrue(tcfaults.clock_synced(str(self.dir / 'synced'), up=10))

    def test_one_fault_over_days_keeps_five_places(self):
        f = self.faults(sign=False)
        for i in range(12):
            self.mono.now += 700
            f.happened('page_hung', 'desk')
        f.happened('helper_crashed', 'program')
        self.assertEqual([r['kind'] for r in f.queue].count('page_hung'), tcfaults.SAME_KEPT)
        self.assertIn('helper_crashed', [r['kind'] for r in f.queue])

    def test_a_slow_round_is_no_sleep(self):
        s = tcfaults.Stalls()
        s.tick(0, 1000)
        s.sway(0, False)
        s.tick(20, 1020)                 # a round of 20 seconds (slow answers), no sleep
        s.sway(20, False)
        s.tick(40, 1040)
        self.assertEqual(s.sway(40, False), ('screen_frozen', 'screen'))
        s = tcfaults.Stalls()
        s.tick(0, 1000)
        s.sway(0, False)
        s.tick(5, 1600)                  # it slept ten minutes
        self.assertIsNone(s.sway(30, False))


class ReviewService(unittest.TestCase):
    def setUp(self):
        self.script = load('thinclient_faults_review', RFS / 'usr/local/sbin/thinclient-faults')
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def service(self):
        svc = self.script.Service.__new__(self.script.Service)
        svc.version, svc.mark_path, svc.mark, svc.later = '20261229-abc1234', str(self.dir / 'start.json'), {}, []
        svc.mode, svc.lock, svc.word_at = None, threading.Lock(), None
        svc.made = []
        svc.faults = mock.Mock()
        svc.faults.quiet = 'unknown'
        svc.faults.happened.side_effect = lambda *a, **k: svc.made.append(a)
        svc.reports = mock.Mock()      # P107
        return svc

    def test_a_restart_in_the_same_start_reports_nothing_again(self):
        before = {'version': '20261228-aaa1111', 'boot': 'B1', 'began': 100.0, 'seen': 400.0, 'up': False,
                  'offered': '20261229-bbb2222', 'told': []}
        (self.dir / 'start.json').write_text(json.dumps(before))
        with mock.patch.object(self.script, 'boot_id', return_value='B1'):
            svc = self.service()
            svc.begin()
            svc.set_mode('work', 10)
        self.assertEqual(svc.made, [])
        self.assertEqual(svc.mark['boot'], 'B1')
        with mock.patch.object(self.script, 'boot_id', return_value='B2'):
            svc = self.service()
            svc.begin()
            self.assertEqual(svc.made, [])               # kept until the mode is known
            svc.set_mode('work', 10)
        self.assertEqual(sorted(k for k, _ in svc.made), ['start_failed', 'update_failed'])

    def test_a_mark_of_another_shape_is_no_crash(self):
        for text in ('[]', '{"told": 5}', '{"told": "abc", "boot": 1}', '{"began": "x", "seen": null}'):
            (self.dir / 'start.json').write_text(text)
            with mock.patch.object(self.script, 'boot_id', return_value='B1'):
                svc = self.service()
                svc.begin()
            self.assertIsInstance(svc.mark['told'], list, text)

    def test_no_answer_keeps_the_last_state(self):
        svc = self.service()
        svc.set_mode('personal', 5)
        svc.faults.personal.assert_called_with(True, at=5)
        svc.faults.quiet = 'personal'
        svc.faults.personal.reset_mock()
        with mock.patch.object(self.script, 'mode_now', return_value=None):
            mode = self.script.mode_now()
            if mode is not None:
                svc.set_mode(mode, 6)
        svc.faults.personal.assert_not_called()
        self.assertEqual(svc.mode, 'personal')
        self.assertEqual(self.script.mode_now(str(self.dir / 'no-socket')), 'none')   # no profile-ctl on this PC
        with mock.patch.object(self.script, 'profile', return_value={}):
            (self.dir / 'sock').write_text('')
            self.assertIsNone(self.script.mode_now(str(self.dir / 'sock')))

    def test_profile_ctl_says_personal_and_only_root_counts(self):
        svc = self.service()
        svc.set_mode('work', 1)
        svc.box, svc.stalls = tcfaults.Box(), tcfaults.Stalls()
        svc.kiosk({'what': 'personal', 'on': True}, 9, uid=1000)      # the kiosk user: not believed
        self.assertEqual(svc.mode, 'work')
        svc.kiosk({'what': 'personal', 'on': True}, 9, uid=0)
        self.assertEqual(svc.mode, 'personal')
        svc.faults.quiet = 'personal'
        svc.kiosk({'what': 'personal', 'on': False}, 9, uid=0)
        self.assertEqual(svc.mode, 'none')
        self.assertEqual(tcfaults.from_kiosk({'what': 'personal'}, 0), None)
        self.assertEqual(tcfaults.from_kiosk({'what': 'personal', 'on': True, 'x': 1}, 0),
                         {'what': 'personal', 'on': True})

    def test_the_journal_from_now_and_on_from_its_cursor(self):
        svc = self.service()
        svc.cursor = None
        self.assertIn('-n', svc.journal_command())
        svc.cursor = 's=abc;i=1'
        command = svc.journal_command()
        self.assertNotIn('-n', command)
        self.assertIn('--after-cursor=s=abc;i=1', command)

    def test_a_storm_of_lines_is_cut(self):
        svc = self.service()
        svc.second, svc.lines = 0, 0
        read = [svc.too_many(now=100.5) for _ in range(80)]
        self.assertEqual(read.count(False), self.script.LINES_PER_SECOND)
        self.assertFalse(svc.too_many(now=101.0))

    def test_shutting_down_is_asked_once_in_five_seconds(self):
        self.script._stopping[0] = None
        with mock.patch.object(self.script.subprocess, 'run') as run:
            run.return_value = mock.Mock(stdout='running\n')
            for _ in range(20):
                self.script.system_stopping()
        self.assertEqual(run.call_count, 1)

    def test_a_late_status_never_ends_personals_quiet(self):
        # review of b1ed33b01, MUST 1: the status was asked before "Personal starts" and its answer comes after it
        svc = self.service()
        self.assertTrue(svc.set_mode('work', 2, asked=1))
        svc.set_mode('personal', 10)                       # profile-ctl's word
        svc.faults.quiet = 'personal'
        svc.faults.personal.reset_mock()
        self.assertFalse(svc.set_mode('work', 11, asked=9))
        self.assertEqual(svc.mode, 'personal')
        svc.faults.personal.assert_not_called()
        self.assertFalse(svc.set_mode('none', 12, asked=10))   # asked at the very moment of the word: older too
        # an end learned from the status alone cuts at the time of the answer, not of the question
        self.assertTrue(svc.set_mode('none', 30, asked=25))
        svc.faults.personal.assert_called_once_with(False, at=30)
        self.assertEqual(svc.mode, 'none')
        tick = self.script.Service.tick.__code__.co_names
        text = (RFS / 'usr/local/sbin/thinclient-faults').read_text(encoding='utf-8')
        body = text[text.index('    def tick(self):'):]
        self.assertLess(body.index('asked = time.monotonic()'), body.index('mode = mode_now()'))
        self.assertIn('self.set_mode(mode, time.monotonic(), asked=asked)', body)
        self.assertIn('set_mode', tick)

    def test_the_work_browsers_words_are_thrown_away_while_personal_runs(self):
        svc = self.service()
        svc.faults.quiet = 'personal'
        for word in ({'what': 'hung'}, {'what': 'crashed'}, {'what': 'back'}):
            svc.web(word)
        self.assertEqual(svc.made, [])
        svc.faults.note.assert_not_called()
        svc.faults.quiet = None
        svc.web({'what': 'hung'})
        self.assertEqual(svc.made, [('page_hung', 'browser')])

    def test_only_the_browsers_lines_are_counted(self):
        svc = self.service()
        svc.second, svc.lines, svc.cursor = 0, 0, None
        read = []
        svc.entry = lambda e: read.append(e.get('_SYSTEMD_UNIT') or e.get('_TRANSPORT') or e.get('_PID'))
        lines = [{'MESSAGE': 'x', '_SYSTEMD_UNIT': tcfaults.KIOSK, '_PID': '700'}] * 120
        lines += [{'MESSAGE': 'k', '_TRANSPORT': 'kernel'}, {'MESSAGE': 's', '_PID': '1'},
                  {'MESSAGE': 'w', '_SYSTEMD_UNIT': tcfaults.WEB, '_PID': '701'}]
        raw = [json.dumps(e).encode() + b'\n' for e in lines]
        reader = mock.MagicMock()
        reader.__enter__.return_value.stdout = raw
        with mock.patch.object(self.script.subprocess, 'Popen', return_value=reader), \
                mock.patch.object(self.script.time, 'monotonic', return_value=500.25), \
                mock.patch.object(self.script.time, 'sleep', side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                svc.journal()
        self.assertEqual(read.count(tcfaults.KIOSK), self.script.LINES_PER_SECOND)
        self.assertIn('kernel', read)                     # the kernel's and systemd's lines always pass
        self.assertIn('1', read)
        self.assertNotIn(tcfaults.WEB, read)              # a browser's line over the number waits for the next second
        self.assertFalse(self.script.Service.browsers({'_PID': '1', '_SYSTEMD_UNIT': tcfaults.KIOSK}))

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX') and os.name == 'posix', 'a Unix socket')
    def test_profile_ctls_word_is_answered_with_one_byte(self):
        svc = self.service()
        path = str(self.dir / 'faults.sock')
        taken = []
        svc.kiosk = lambda msg, pid, uid: taken.append(msg) or msg['what'] == 'personal'
        me = mock.Mock(pw_uid=os.getuid(), gr_gid=os.getgid())
        with mock.patch.object(self.script, 'SOCK', path), \
                mock.patch.object(self.script.pwd, 'getpwnam', return_value=me), \
                mock.patch.object(self.script.grp, 'getgrnam', return_value=me), \
                mock.patch.object(self.script.os, 'chown'):      # to root: only root may; not the point here
            threading.Thread(target=svc.serve, daemon=True).start()
            for _ in range(100):
                if os.path.exists(path):
                    break
                threading.Event().wait(0.02)
            ctl = load('thinclient_profile_ctl_answer', RFS / 'usr/local/sbin/thinclient-profile-ctl')
            self.assertTrue(ctl.faults_tell(True, path))
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:   # any other word: no answer
                conn.settimeout(2)
                conn.connect(path)
                conn.sendall(b'{"what": "beat"}\n')
                self.assertEqual(conn.recv(1), b'')
        self.assertEqual([m['what'] for m in taken], ['personal', 'beat'])


class WebWindow(unittest.TestCase):
    """The Browser's websites (the coordinator, 29 December 2026: as the Windows client, part "browser")."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_the_words_go_through_the_runtime_folder(self):
        host = load('thinclient_web_bt_host_faults', RFS / 'usr/local/sbin/thinclient-web-bt-host')
        self.assertEqual(host.fault({'type': 'fault', 'what': 'hung', 'url': PRIVATE[3]}, str(self.dir)),
                         {'type': 'fault', 'ok': True})
        self.assertEqual(host.fault({'type': 'fault', 'what': 'tell', 'text': PRIVATE[0]}, str(self.dir)),
                         {'type': 'fault', 'ok': False})
        host.fault({'type': 'fault', 'what': 'crashed'}, str(self.dir))
        path = self.dir / tcfaults.WEB_FILE
        self.assertNotIn(PRIVATE[3], path.read_text())
        self.assertEqual(tcfaults.web_take(str(path)), [{'what': 'hung'}, {'what': 'crashed'}])
        self.assertFalse(path.exists())
        self.assertEqual(tcfaults.web_take(str(path)), [])
        for i in range(30):
            tcfaults.web_add(str(self.dir), {'what': 'back'})
        self.assertEqual(len(tcfaults.web_take(str(path))), tcfaults.WEB_KEPT)

    def test_a_link_or_another_shape_is_not_read(self):
        path = self.dir / tcfaults.WEB_FILE
        for text in ('{"what": "hung"}', '[1, "hung", {"what": "x"}]', 'x' * 5000):
            path.write_text(text)
            self.assertEqual(tcfaults.web_take(str(path)), [], text[:20])
        if hasattr(os, 'symlink') and os.name == 'posix':
            (self.dir / 'other').write_text('[{"what": "hung"}]')
            os.symlink(self.dir / 'other', path)
            self.assertEqual(tcfaults.web_take(str(path)), [])
            self.assertTrue((self.dir / 'other').exists())

    def test_the_service_makes_them_reports_of_the_browser(self):
        script = load('thinclient_faults_web', RFS / 'usr/local/sbin/thinclient-faults')
        svc = script.Service.__new__(script.Service)
        made = []
        svc.faults = mock.Mock()
        svc.faults.happened.side_effect = lambda *a, **k: made.append(a)
        for word in ({'what': 'hung'}, {'what': 'back'}, {'what': 'crashed'}):
            svc.web(word)
        self.assertEqual(made, [('page_hung', 'browser'), ('page_crashed', 'browser')])
        self.assertTrue(script.WEB_RUN.endswith('/session/run'))

    def test_the_web_extension_asks_its_page_and_leaves_a_box_alone(self):
        web = RFS / 'usr/share/thinclient/web-extension'
        self.assertEqual((web / 'alive.js').read_bytes(), (EXTENSION / 'alive.js').read_bytes())   # the Desk's own
        manifest = json.loads((web / 'manifest.json').read_text(encoding='utf-8'))
        entries = {tuple(e['js']): e for e in manifest['content_scripts']}
        for name in ('box.js', 'alive.js'):
            self.assertNotIn('world', entries[(name,)], name)
            self.assertTrue(entries[(name,)].get('all_frames'), name)
            self.assertEqual(entries[(name,)].get('run_at'), 'document_start', name)
            self.assertEqual(entries[(name,)].get('matches'), ['<all_urls>'], name)
        self.assertNotIn(('box-main.js',), entries)
        self.assertFalse((web / 'box-main.js').exists())
        background = (web / 'background.js').read_text(encoding='utf-8')
        for word in ("{type: 'fault', what}", 'WF_HUNG = 15000', 'WF_EVERY = 5000', 'boxed.has(doc.tabId)',
                     "line.name !== 'thinclient-print'", 'if (chrome.runtime.onConnect)', 'if (chrome.tabs.onRemoved)'):
            self.assertIn(word, background)
        told = background[background.index('function wfTell'):].split('\n', 3)
        self.assertNotIn('url', ' '.join(told[:3]))


class BrowserBox(unittest.TestCase):
    """Review of b1ed33b01, MUST 2: nothing of ours in a website's world; the browser's own events only."""

    def test_the_browsers_box_js_changes_nothing_of_the_page(self):
        web = RFS / 'usr/share/thinclient/web-extension'
        text = (web / 'box.js').read_text(encoding='utf-8')
        code = '\n'.join(l for l in text.splitlines() if not l.lstrip().startswith('//'))
        for word in ('defineProperty', 'createElement', 'dispatchEvent', 'preventDefault', 'returnValue',
                     'window.alert', 'documentElement', 'world'):
            self.assertNotIn(word, code, word)
        self.assertIn("window.addEventListener('beforeunload'", code)
        self.assertIn('if (!e.isTrusted) return;', code)
        self.assertIn("setTimeout(() => { tell('thinclient-box', false); }, 0);", code)
        self.assertIn("window.addEventListener('beforeprint'", code)
        self.assertIn("window.addEventListener('afterprint'", code)
        self.assertIn('chrome.runtime.connect({name})', code)
        background = (web / 'background.js').read_text(encoding='utf-8')
        self.assertIn("line.name !== 'thinclient-box' && line.name !== 'thinclient-print'", background)
        # the Desk keeps its own two scripts
        self.assertTrue((EXTENSION / 'box-main.js').exists())
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('box-main.js', [n for e in manifest['content_scripts'] for n in e['js']])


def _net_with_faults():
    """The freeze branch's harness of the Desk extension's net (tests/test_thinclient_box.py, NET), with the fault words
    it sent and a page that answers that it is hidden."""
    from tests import test_thinclient_box as box
    # node FILE A B: process.argv is [node, FILE, A, B]; the harness reads its script and steps as argv[2] and argv[3]
    net = box.NET
    out = "console.log(JSON.stringify({box: native.filter((m) => m.type === 'box'), asked, counts: out,"
    for part in (out, "if (answering.has(id)) return Promise.resolve({alive: true});", "const waiting = new Map(),",
                 "vm.runInNewContext(s, {show, live, deaf, leave, drop, again});", "process.argv.slice(2)",
                 "out.push(native.filter((m) => m.type === 'box').length)"):
        assert part in net, part
    net = net.replace("if (answering.has(id)) return Promise.resolve({alive: true});",
                      "if (answering.has(id)) return Promise.resolve({alive: true, hidden: hidden.has(id)});")
    net = net.replace("const waiting = new Map(),", "const hidden = new Set(), waiting = new Map(),")
    net = net.replace("vm.runInNewContext(s, {show, live, deaf, leave, drop, again});",
                      "vm.runInNewContext(s, {show, live, deaf, leave, drop, again, hide: (id) => hidden.add(id)});")
    net = net.replace("out.push(native.filter((m) => m.type === 'box').length)",
                      "out.push(native.filter((m) => m.type === 'fault' && m.what !== 'beat').length)")
    return net.replace(out, "console.log(JSON.stringify({faults: native.filter((m) => m.type === 'fault' && "
                            "m.what !== 'beat'), asked, counts: out,")


@unittest.skipUnless(shutil.which('node'), 'needs node')
class OneWatcher(unittest.TestCase):
    """Review of b1ed33b01: the Desk's "hung" comes from the net's round; nothing else asks a page."""

    FRAMES = ("show([['top', 0, 'https://desk.example.com/'], "
              "['ed', 1, 'https://office.example.com/web-apps/apps/documenteditor/main/index.html'], "
              "['f2', 2, 'https://files.example.com/x']])")

    def run_net(self, *steps):
        with tempfile.TemporaryDirectory() as folder:
            probe = Path(folder) / 'net.js'
            probe.write_bytes(_net_with_faults().encode('utf-8'))
            done = subprocess.run(['node', str(probe), str(EXTENSION / 'background.js'), json.dumps(list(steps))],
                                  capture_output=True, text=True, encoding='utf-8', timeout=30)
        if done.returncode:
            raise AssertionError(done.stderr[:1500])
        return json.loads(done.stdout.strip().splitlines()[-1])

    def rounds(self, first, last):
        return [f'at {n}' for n in range(first, last + 1, 2000)]

    def test_the_top_frame_and_the_editor_hang_after_15_seconds_once(self):
        out = self.run_net(self.FRAMES, "['top','ed','f2'].forEach(live)", 'at 0', "['top','ed','f2'].forEach(deaf)",
                           *self.rounds(2000, 24000), "live('top')", "live('ed')", 'at 26000')
        self.assertEqual(out['faults'], [{'type': 'fault', 'what': 'hung', 'part': 'desk'},
                                         {'type': 'fault', 'what': 'hung', 'part': 'editor'},
                                         {'type': 'fault', 'what': 'back', 'part': 'desk'},
                                         {'type': 'fault', 'what': 'back', 'part': 'editor'}])
        # asked at 2000: 15 seconds later is 17000, so the round at 18000 tells it, and no round after it again
        self.assertEqual(out['counts'][:9], [0] * 9)
        self.assertEqual(out['counts'][9:13], [2, 2, 2, 2])

    def test_a_hidden_page_or_one_that_never_answered_is_not_hung(self):
        out = self.run_net(self.FRAMES, "hide('top')", "live('top')", 'at 0', "deaf('top')", *self.rounds(2000, 24000))
        self.assertEqual(out['faults'], [])

    def test_a_late_round_counts_from_then_on(self):
        out = self.run_net(self.FRAMES, "live('top')", 'at 0', "deaf('top')", 'at 2000', 'at 40000',
                           *self.rounds(42000, 56000))
        self.assertEqual(out['counts'][-1], 1)
        self.assertEqual(out['counts'][-2], 0, 'counted from the late round at 40000: told at 56000')

    def test_nothing_else_asks_a_page(self):
        text = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        self.assertEqual(text.count("{type: 'tc-alive'}"), 1)
        rnd = text[text.index('async function faultRound() {'):]
        rnd = rnd[:rnd.index('\n}\n')]
        self.assertNotIn('sendMessage', rnd)
        net = text[text.index('async function netRound() {'):]
        self.assertLess(net.index('faultHung(now);'), net.index('netAsk(id, doc)'))
        hung = text[text.index('function faultHung(now) {'):]
        hung = hung[:hung.index('\n}\n')]
        for word in ("doc.frameId !== 0 && doc.part !== 'editor'", 'boxed.has(doc.tabId)', 'doc.calm = now',
                     '!doc.answered', 'doc.hidden', 'FAULT_HUNG'):
            self.assertIn(word, hung)
        self.assertNotIn('FAULT_FRAMES', text)


class PrintWindow(unittest.TestCase):
    def test_a_print_window_is_marked_for_the_watch_only(self):
        bridge = (EXTENSION / 'box.js').read_text(encoding='utf-8')
        self.assertIn("addEventListener('beforeprint'", bridge)
        self.assertIn("addEventListener('afterprint'", bridge)
        self.assertIn("chrome.runtime.connect({name: 'thinclient-print'})", bridge)
        background = (EXTENSION / 'background.js').read_text(encoding='utf-8')
        self.assertIn("line.name === 'thinclient-print'", background)
        self.assertIn('for (const line of faultPrints)', background)
        # never a box for the Desk (tcbox.py): the box lines are untouched
        self.assertNotIn("'print'", background[background.index('const BOX_KINDS'):].split('\n', 1)[0])
        self.assertEqual(tcfaults.from_kiosk({'what': 'box', 'open': True, 'kind': 'print'}), {'what': 'box', 'open': True})


class Helpers(unittest.TestCase):
    def test_the_consent_host_passes_the_watch_from_its_own_thread(self):
        text = (RFS / 'usr/local/sbin/thinclient-consent-host').read_text(encoding='utf-8')
        loop = text[text.index('def from_extension():'):]
        self.assertLess(loop.index("msg.get('type') == 'fault'"), loop.index('work.put(msg)'))
        self.assertEqual(text.count("msg.get('type') == 'fault'"), 1)

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX') and os.name == 'posix', 'a Unix socket')
    def test_profile_ctl_tells_before_the_browser_opens_and_at_the_end(self):
        ctl = load('thinclient_profile_ctl_faults', RFS / 'usr/local/sbin/thinclient-profile-ctl')
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        path = str(d / 'faults.sock')
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
        server.listen(1)
        self.addCleanup(server.close)
        got = []

        def answer(byte):
            conn, _ = server.accept()
            with conn:
                got.append(json.loads(conn.recv(256)))
                if byte:
                    conn.sendall(byte)
                else:
                    threading.Event().wait(1.5)
        helper = threading.Thread(target=answer, args=(b'1',), daemon=True)
        helper.start()
        self.assertTrue(ctl.faults_tell(True, path))
        helper.join(2)
        self.assertEqual(got, [{'what': 'personal', 'on': True}])
        helper = threading.Thread(target=answer, args=(b'',), daemon=True)
        helper.start()
        began = time.monotonic()
        self.assertFalse(ctl.faults_tell(False, path))        # no answer: at most about a second, then on
        self.assertLess(time.monotonic() - began, 1.4)
        self.assertEqual(got[-1], {'what': 'personal', 'on': False})
        self.assertFalse(ctl.faults_tell(False, str(d / 'none.sock')))
        text = (RFS / 'usr/local/sbin/thinclient-profile-ctl').read_text(encoding='utf-8')
        self.assertLess(text.index('faults_tell(True)'), text.index('if not sys_.start(UNIT):'))
        self.assertLess(text.index('faults_tell(False)'), text.index('self.window.end_personal()'))


class RefusedStart(Base):
    """A refused start before this one (owner, 31 December 2026): thinclient-stick's good mark gives the note's code
    word and time, and one report start_failed, part start, goes with the code alone in its log."""

    def test_the_word_from_root_carries_a_known_code_and_a_time_only(self):
        self.assertEqual(tcfaults.from_kiosk({'what': 'refused', 'code': 'refused_check', 'at': 5, 'text': PRIVATE[0]},
                                             0), {'what': 'refused', 'code': 'refused_check', 'at': 5.0})
        self.assertEqual(tcfaults.from_kiosk({'what': 'refused', 'code': 'refused_start_line'}, 0),
                         {'what': 'refused', 'code': 'refused_start_line'})
        for bad in ({'what': 'refused'}, {'what': 'refused', 'code': 'other'}, {'what': 'refused', 'code': PRIVATE[0]},
                    {'what': 'refused', 'code': 'refused_check '}, {'what': 'refused', 'code': ['refused_check']}):
            self.assertIsNone(tcfaults.from_kiosk(bad, 0), bad)
        for at in ('5', None, float('nan'), float('inf'), -float('inf'), True, 10 ** 400, -10 ** 400, 1e300, [1]):
            self.assertNotIn('at', tcfaults.from_kiosk({'what': 'refused', 'code': 'refused_check', 'at': at}, 0), at)
        # from anyone but root a refused-start word is not read at all, whatever its fields hold
        for uid in (None, 1000, 1):
            self.assertIsNone(tcfaults.from_kiosk({'what': 'refused', 'code': 'refused_check', 'at': 10 ** 400}, uid))
        self.assertEqual(tcfaults.REFUSED_CODES, ('refused_start_line', 'refused_check'))
        self.assertLessEqual(set(tcfaults.REFUSED_CODES), set(tcfaults.EVENTS))
        text = (LIB / 'tcfaults.py').read_text(encoding='utf-8')
        self.assertIn('start_failed means "did not start"', text)

    def test_one_report_with_the_code_alone_written_and_synced(self):
        synced = []
        f = self.faults(write_synced=lambda path, text: synced.append((path, json.loads(text))))
        at = self.wall.now - 3600
        self.assertTrue(f.refused('refused_check', at))
        self.assertEqual(len(synced), 1, 'the queue is written and synced before the answer')
        (report,) = synced[0][1]['queue']
        self.assertEqual({k: v for k, v in report.items() if k != 'id'},
                         {'v': 1, 'client': 'thin', 'version': '20261229-abc1234', 'at': at, 'kind': 'start_failed',
                          'part': 'start', 'mode': 'none', 'again': 0, 'up_s': 0,
                          'log': [{'s': 0, 'e': 'refused_check'}]})
        self.assertFalse(f.refused('not_a_code', at))
        self.assertEqual(f.waiting, 1)

    def test_the_reports_time_is_the_notes_when_plausible_else_now(self):
        now = self.wall.now
        for at, want in ((now - 60, now - 60), (now - 7 * 86400, now - 7 * 86400), (now + 60, now),
                         (now - 7 * 86400 - 1, now), (None, now), (float('nan'), now), ('x', now), (10 ** 400, now),
                         (-10 ** 400, now), (float('inf'), now), (True, now)):
            with self.subTest(at=at):
                self.assertEqual(tcfaults.refused_at(at, now), want)
        f = self.faults(write_synced=lambda path, text: None)
        f.refused('refused_start_line', now + 3600)
        self.assertEqual(f.queue[-1]['at'], now)

    def test_a_queue_that_is_not_written_says_no(self):
        def broken(path, text):
            raise OSError('disk full')
        f = self.faults(write_synced=broken)
        self.assertFalse(f.refused('refused_check', self.wall.now))
        self.assertEqual(f.waiting, 0, 'not kept in memory either: the note stays and nothing is sent twice')

    def test_the_real_writer_syncs_and_the_report_is_read_back(self):
        store = self.dir / 'faults' / 'reports.json'
        with mock.patch.object(tcfaults.os, 'fsync', wraps=os.fsync) as fsync:
            self.assertTrue(self.faults(store=store).refused('refused_start_line', self.wall.now - 10))
        self.assertEqual(fsync.call_count, 2, 'the file and its folder')
        again = self.faults(store=store)
        self.assertEqual(again.queue[0]['log'], [{'s': 0, 'e': 'refused_start_line'}])
        self.assertEqual(again.queue[0]['kind'], 'start_failed')

    def test_it_goes_signed_with_the_pcs_own_key_without_a_ticket(self):
        ticket = mock.Mock(return_value=None)
        f = self.faults(ticket=ticket, write_synced=lambda path, text: None)
        f.refused('refused_check', self.wall.now - 5)
        self.drain(f)
        (origin, body), = self.net.bodies
        self.assertEqual(set(body), {'report', 'key', 'signature'})
        ticket.assert_not_called()
        sent = json.loads(body['report'])
        self.assertEqual((sent['kind'], sent['part'], sent['log']), ('start_failed', 'start',
                                                                     [{'s': 0, 'e': 'refused_check'}]))
        self.assertEqual(f.waiting, 0)

    def test_it_stays_queued_on_not_known_and_without_a_key_that_counts(self):
        f = self.faults(write_synced=lambda path, text: None)
        self.net.answers = [(403, 'not_known')]
        f.refused('refused_check', self.wall.now - 5)
        self.assertEqual(f.send_one(), tcfaults.HOUR)
        self.assertEqual(f.waiting, 1)
        nobody = self.faults(sign=False, store=self.dir / 'other.json', write_synced=lambda path, text: None)
        nobody.refused('refused_check', self.wall.now - 5)
        self.assertGreater(nobody.send_one(), 0)       # no key that counts and nobody signed in: it waits
        self.assertEqual(nobody.waiting, 1)


class RefusedStartService(unittest.TestCase):
    def setUp(self):
        self.script = load('thinclient_faults_refused', RFS / 'usr/local/sbin/thinclient-faults')
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)

    def service(self, on_disk=True, taken=True):
        svc = self.script.Service.__new__(self.script.Service)
        svc.version, svc.mark_path, svc.mark, svc.later = '20261229-abc1234', str(self.dir / 'start.json'), {}, []
        svc.mode, svc.lock, svc.word_at, svc.on_disk = 'none', threading.Lock(), None, on_disk
        svc.box, svc.stalls = tcfaults.Box(), tcfaults.Stalls()
        svc.faults = mock.Mock()
        svc.faults.refused.return_value = taken
        svc.reports = mock.Mock()      # P107
        return svc

    def test_only_root_asks_and_one_report_a_start(self):
        svc = self.service()
        self.assertFalse(svc.kiosk({'what': 'refused', 'code': 'refused_check', 'at': 1.0}, 9, uid=1000))
        svc.faults.refused.assert_not_called()
        self.assertTrue(svc.kiosk({'what': 'refused', 'code': 'refused_check', 'at': 1.0}, 9, uid=0))
        svc.faults.refused.assert_called_once_with('refused_check', 1.0)
        self.assertTrue(json.loads((self.dir / 'start.json').read_text())['refused'])
        self.assertTrue(svc.kiosk({'what': 'refused', 'code': 'refused_start_line'}, 9, uid=0))   # already: the note may go
        svc.faults.refused.assert_called_once()

    def test_no_yes_while_the_queue_is_in_memory_or_not_written(self):
        svc = self.service(on_disk=False)
        self.assertFalse(svc.kiosk({'what': 'refused', 'code': 'refused_check'}, 9, uid=0))
        svc.faults.refused.assert_not_called()
        svc = self.service(taken=False)
        self.assertFalse(svc.kiosk({'what': 'refused', 'code': 'refused_check'}, 9, uid=0))
        self.assertNotIn('refused', svc.mark)

    def test_the_mark_keeps_it_through_a_restart_of_the_service_in_the_same_start(self):
        (self.dir / 'start.json').write_text(json.dumps({'boot': 'B1', 'refused': True, 'up': True}))
        with mock.patch.object(self.script, 'boot_id', return_value='B1'):
            svc = self.service()
            svc.begin()
        self.assertTrue(svc.mark['refused'])
        with mock.patch.object(self.script, 'boot_id', return_value='B2'):
            svc = self.service()
            svc.begin()
        self.assertFalse(svc.mark.get('refused'))

    @unittest.skipIf(os.name == 'nt', 'a Unix socket')
    def test_one_word_never_ends_the_socket(self):
        # a word the socket cannot use (a huge number, a broken line, a failure inside) is dropped; the next is read
        svc = self.service()
        sock = self.dir / 'f.sock'
        me = mock.Mock(pw_uid=os.getuid(), gr_gid=os.getgid())     # this test's user stands for the kiosk user
        with mock.patch.object(self.script, 'SOCK', str(sock)), mock.patch.object(self.script.os, 'chown'), \
                mock.patch.object(self.script.pwd, 'getpwnam', return_value=me), \
                mock.patch.object(self.script.grp, 'getgrnam', return_value=me):
            worker = threading.Thread(target=svc.serve, daemon=True)
            worker.start()
            for _ in range(100):
                if sock.exists():
                    break
                time.sleep(0.05)

            def say(text):
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                    conn.settimeout(5)
                    conn.connect(str(sock))
                    conn.sendall(text + b'\n')
                    try:
                        return conn.recv(1)
                    except OSError:
                        return b''
            big = ('{"what": "refused", "code": "refused_check", "at": ' + '9' * 400 + '}').encode()
            with mock.patch.object(svc, 'kiosk', side_effect=[RuntimeError('inside'), True, True]) as kiosk:
                self.assertEqual(say(big), b'')
                self.assertEqual(say(b'not json'), b'')
                self.assertEqual(say(b'{"what": "beat"}'), b'')               # RuntimeError inside: dropped
                self.assertEqual(say(b'{"what": "beat"}'), b'1')              # the socket still serves
                self.assertTrue(worker.is_alive())
            self.assertEqual(kiosk.call_count, 2, 'the huge number from this test user is never handed on')

    def test_the_socket_answers_only_when_taken(self):
        text = (RFS / 'usr/local/sbin/thinclient-faults').read_text(encoding='utf-8')
        self.assertIn("if uid not in (0, kiosk_uid):", text)
        self.assertIn("elif what == 'refused' and uid == 0:", text)
        self.assertIn("conn.sendall(b'1')", text)


class StuckKiosk(Base):
    """A kiosk that did not end at the session's end, even when killed (owner, 1 January 2027: "yes, restart it by
    itself and report why"): thinclient-lock says "stuck" just before it restarts the PC; one report of its own,
    screen_frozen, part screen, with kiosk_not_ended at s 0, written and synced first."""

    def test_the_word_is_roots_only_and_carries_nothing_else(self):
        self.assertEqual(tcfaults.from_kiosk({'what': 'stuck', 'text': PRIVATE[0], 'part': 'desk'}, 0),
                         {'what': 'stuck'})
        for uid in (None, 1000, 1):
            self.assertIsNone(tcfaults.from_kiosk({'what': 'stuck'}, uid))
        self.assertEqual(tcfaults.STUCK_CODE, 'kiosk_not_ended')
        self.assertIn(tcfaults.STUCK_CODE, tcfaults.EVENTS)
        events = json.loads(EVENTS_COPY.read_text(encoding='utf-8'))['events']
        self.assertEqual(events['kiosk_not_ended'],
                         ['The screen program did not end, even when stopped by force; the PC was restarted', False])

    def test_a_kiosk_not_started_again_has_its_own_code(self):
        self.assertEqual(tcfaults.from_kiosk({'what': 'stuck', 'why': 'not_started'}, 0),
                         {'what': 'stuck', 'why': 'not_started'})
        self.assertEqual(tcfaults.from_kiosk({'what': 'stuck', 'why': 'other'}, 0), {'what': 'stuck'})
        self.assertIsNone(tcfaults.from_kiosk({'what': 'stuck', 'why': 'not_started'}, 1000))
        self.assertIn('kiosk_not_started', tcfaults.EVENTS)
        events = json.loads(EVENTS_COPY.read_text(encoding='utf-8'))['events']
        self.assertEqual(events['kiosk_not_started'],
                         ['The screen program did not start again after a session ended; the PC was restarted', False])
        f = self.faults()
        self.assertTrue(f.stuck('not_started'))
        self.assertEqual(f.queue[-1]['log'][-1], {'s': 0, 'e': 'kiosk_not_started'})
        self.assertEqual((f.queue[-1]['kind'], f.queue[-1]['part']), ('screen_frozen', 'screen'))

    def test_one_report_with_what_came_before_and_the_code_written_and_synced(self):
        synced = []
        f = self.faults(write_synced=lambda path, text: synced.append(json.loads(text)))
        f.note('signed_out')
        self.mono.now += 200
        self.assertTrue(f.stuck())
        self.assertEqual(len(synced), 1, 'the queue is written and synced before the answer')
        (report,) = synced[0]['queue']
        self.assertEqual((report['kind'], report['part'], report['mode'], report['again'], report['up_s']),
                         ('screen_frozen', 'screen', 'work', 0, 321))
        self.assertEqual(report['log'], [{'s': 200, 'e': 'signed_out'}, {'s': 0, 'e': 'kiosk_not_ended'}])
        self.assertEqual(report['mem'], {'total_mb': 4000, 'free_mb': 1200, 'app_mb': 700})
        self.assertEqual(tcfaults.rebuilt(report)['log'], report['log'], 'read back from the stick as it was')

    def test_always_its_own_report_never_an_again_of_an_earlier_one(self):
        f = self.faults(write_synced=lambda path, text: None)
        first = f.happened('screen_frozen', 'screen')
        self.mono.now += 60
        self.assertTrue(f.stuck())
        self.assertEqual(f.waiting, 2)
        self.assertNotEqual(f.queue[-1]['id'], first)
        self.assertEqual(f.queue[-1]['log'][-1], {'s': 0, 'e': 'kiosk_not_ended'})
        self.mono.now += 60                     # a later screen_frozen of the screen counts as again of this one
        self.assertEqual(f.happened('screen_frozen', 'screen'), f.queue[-1]['id'])

    def test_while_personal_runs_only_what_personal_may_send(self):
        f = self.faults(write_synced=lambda path, text: None)
        f.personal(True)
        f.stuck()
        report = f.queue[-1]
        self.assertEqual((report['kind'], report['part'], report['mode'], report['up_s']),
                         ('screen_frozen', 'browser', 'personal', 0))
        self.assertNotIn('log', report)
        self.assertNotIn('mem', report)

    def test_a_queue_that_is_not_written_says_no_and_the_report_is_still_sent(self):
        def broken(path, text):
            raise OSError('disk full')
        f = self.faults(write_synced=broken)
        self.assertFalse(f.stuck())
        self.assertEqual(f.waiting, 1, 'kept in memory: it may still go out before the restart')
        self.drain(f)
        (origin, body), = self.net.bodies
        self.assertEqual(json.loads(body['report'])['log'][-1], {'s': 0, 'e': 'kiosk_not_ended'})

    def test_after_the_restart_it_goes_from_the_queue_once(self):
        store = self.dir / 'faults' / 'reports.json'
        self.assertTrue(self.faults(store=store).stuck())
        again = self.faults(store=store)        # the next start reads the queue
        self.assertEqual(again.waiting, 1)
        self.drain(again)
        self.assertEqual(len(self.net.bodies), 1)
        self.assertEqual(again.waiting, 0)


class StuckKioskService(unittest.TestCase):
    def setUp(self):
        self.script = load('thinclient_faults_stuck', RFS / 'usr/local/sbin/thinclient-faults')

    def service(self, on_disk=True, kept=True):
        svc = self.script.Service.__new__(self.script.Service)
        svc.mode, svc.lock, svc.on_disk, svc.mark = 'work', threading.Lock(), on_disk, {}
        svc.box, svc.stalls = tcfaults.Box(), tcfaults.Stalls()
        svc.faults = mock.Mock()
        svc.faults.stuck.return_value = kept
        return svc

    def test_only_root_and_yes_only_when_kept_on_tc_data(self):
        svc = self.service()
        self.assertFalse(svc.kiosk({'what': 'stuck'}, 9, uid=1000))
        svc.faults.stuck.assert_not_called()
        self.assertTrue(svc.kiosk({'what': 'stuck'}, 9, uid=0))
        svc.faults.stuck.assert_called_once_with()
        self.assertFalse(self.service(on_disk=False).kiosk({'what': 'stuck'}, 9, uid=0))
        self.assertFalse(self.service(kept=False).kiosk({'what': 'stuck'}, 9, uid=0))
        svc = self.service()
        self.assertTrue(svc.kiosk({'what': 'stuck', 'why': 'not_started'}, 9, uid=0))
        svc.faults.stuck.assert_called_once_with('not_started')

    def test_the_socket_answers_0_when_not_kept(self):
        text = (RFS / 'usr/local/sbin/thinclient-faults').read_text(encoding='utf-8')
        self.assertIn("elif what == 'stuck' and uid == 0:", text)
        self.assertIn("elif msg['what'] == 'stuck':\n                            conn.sendall(b'0')", text)


if __name__ == '__main__':
    unittest.main()
