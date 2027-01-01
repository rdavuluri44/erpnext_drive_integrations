"""Work and Personal on the thin client (P236; owner, 13 December 2026), the thin client's side: the machine settings,
the start page's choice, the session log (queue, resend, end reasons, sessions left open), the personal session's
start, idle, time window and wipe, its firewall rule, policy, block list and DNS filter, the helper's routes, the "Personal"
bar and the unit files. The image's own files are imported for real; only root's actions (mount, nft, systemctl), the
compositor, the ERP and the clock are faked. What needs the virtual PC is listed in the guide
(docs/guides/thin-client-personal.md). Written with AI assistance (Claude)."""
import http.client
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
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
import thinclient as tc  # noqa: E402
import tcpersonal  # noqa: E402
import tcsession  # noqa: E402
import tcsettings  # noqa: E402
import tcweb  # noqa: E402
import tcwindow  # noqa: E402

DESK = 'https://desk.example.com/'
ORIGIN = 'https://desk.example.com'
TMP = tempfile.TemporaryDirectory()
os.environ['THINCLIENT_LIB'] = str(LIB)
os.environ['THINCLIENT_BROWSER_FLAGS'] = os.path.join(TMP.name, 'browser-flags')
os.environ['THINCLIENT_PERSONAL_POLICY_D'] = os.path.join(TMP.name, 'policy.d')
Path(TMP.name, 'browser-flags').write_text("--kiosk '--lang=de-DE' --force-device-scale-factor=1.25\n")
os.makedirs(os.path.join(TMP.name, 'policy.d'))
Path(TMP.name, 'policy.d', 'zz-ca.json').write_text('{"CACertificates": []}\n')


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


ctl_mod = load('thinclient_profile_ctl', RFS / 'usr/local/sbin/thinclient-profile-ctl')
dns_mod = load('thinclient_personal_dns', RFS / 'usr/local/sbin/thinclient-personal-dns')
helper_mod = load('thinclient_web_helper_p236', RFS / 'usr/local/sbin/thinclient-web-helper')
end_mod = load('tcpersonal_end', LIB / 'tcpersonal-end')
blocklist_mod = load('blocklist_tool', MODULE / 'blocklist.py')
SID, SID2 = 'a' * 32, 'b' * 32
TICKET = 'v1.' + 'e' * 40 + '.' + 's' * 43


# ---------- the machine settings ----------

class Settings(unittest.TestCase):
    def test_defaults_ranges_and_left_out_of_the_signed_file(self):
        s = tcsettings.check({'desk_url': DESK})
        self.assertEqual(s['personal'], {'memory_max_mb': 1500, 'session_mb': 1024, 'ports': [80, 443],
                                         'extension_sources': [], 'offer_wait_seconds': 20})
        for bad in ({'offer_wait_seconds': -1}, {'offer_wait_seconds': 61}, {'offer_wait_seconds': True},
                    {'memory_max_mb': 399}, {'memory_max_mb': 4001}, {'session_mb': 255}, {'session_mb': 4097},
                    {'ports': []}, {'ports': [443, 443]}, {'ports': [70000]}, {'extension_sources': ['http://x.example']},
                    {'extension_sources': ['https://x.example/*'] * 11}, {'colour': 'red'}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'desk_url': DESK, 'personal': bad})
        ok = tcsettings.check({'personal': {'memory_max_mb': 4000, 'session_mb': 256, 'ports': [443],
                                            'extension_sources': ['https://ext.example.net/*']}})
        self.assertEqual(ok['personal']['ports'], [443])
        self.assertNotIn('personal', tc.settings_file(tc.check_profile({}), 3))     # older images still take it
        signed = tc.settings_file(tc.check_profile({'personal': {'session_mb': 512}}), 3)
        self.assertEqual(signed['personal'], {'session_mb': 512})

    def test_files_and_the_company_hosts(self):
        s = tcsettings.check({'desk_url': DESK, 'allowed_hosts': ['sso.example.org', 'id.example.org'],
                              'update_url': 'https://updates.example.net/tc/',
                              'tailnet': {'login_server': 'https://vpn.example.net',
                                          'signin_address': '100.64.0.5', 'signin_hosts': ['id.example.org']}})
        files = tcsettings.files(s)
        self.assertEqual(json.loads(files['etc/thinclient-personal/personal.json'][0])['session_mb'], 1024)
        hosts = files['etc/thinclient-personal/company-hosts'][0].split()
        for h in ('desk.example.com', 'sso.example.org', 'id.example.org', 'updates.example.net', 'vpn.example.net'):
            self.assertIn(h, hosts)
        self.assertIn('MemoryMax=1500M', files['etc/systemd/system/thinclient-personal.service.d/memory.conf'][0])
        # the start page's two buttons may open the helper's /choose, nothing else of it
        self.assertIn('http://127.0.0.1:8768/choose', tcsettings.chromium_policy(s)['URLAllowlist'])
        self.assertNotIn('http://127.0.0.1:8768', tcsettings.chromium_policy(s)['URLAllowlist'])

    def test_the_start_page_learns_how_long_to_wait_for_the_offer(self):
        # single update (13 December 2026): a machine value, 20 s by default, 0 to 60
        for given, want in (({}, 20), ({'personal': {'offer_wait_seconds': 0}}, 0),
                            ({'personal': {'offer_wait_seconds': 60}}, 60)):
            config = tcsettings.files(tcsettings.check(dict({'desk_url': DESK}, **given)))[
                tcsettings.PAGES_DIR.lstrip('/') + '/config.js'][0]
            self.assertEqual(json.loads(config[len('window.TC = '):].rstrip().rstrip(';'))['offer_wait'], want)
        self.assertEqual(tc.settings_file(tc.check_profile({'personal': {'offer_wait_seconds': 30}}), 3)['personal'],
                         {'offer_wait_seconds': 30})


# ---------- the start page ----------

class StartPage(unittest.TestCase):
    PAGE = (RFS / 'usr/share/thinclient/pages/start.html').read_text(encoding='utf-8')

    def test_the_choice_shows_only_when_offered(self):
        self.assertIn("if (await sign('personal-offered.js')) { choose(); return; }", self.PAGE)
        self.assertIn("location.replace(answered ? next : WORK_LATE); return;", self.PAGE)   # otherwise on to Work
        self.assertIn('href="http://127.0.0.1:8768/choose?profile=work"', self.PAGE)
        self.assertIn('href="http://127.0.0.1:8768/choose?profile=personal"', self.PAGE)
        # P236 follow-up (owner, 15 December 2026): the time-record notice is no longer shown; the record goes on
        self.assertNotIn('recorded', self.PAGE)
        # items 177-177c (owner, 28 December 2026): "Guest" on the screen, the agreed texts word for word
        self.assertIn('<b>Guest</b>\n      <small>Your own browsing. Sign in first. Nothing is saved on this PC.</small>',
                      self.PAGE)
        self.assertNotIn('<b>Personal</b>', self.PAGE)
        self.assertIn('.choose{display:none', self.PAGE)
        # an offer that ends while the choice is on screen: straight on to the Desk
        self.assertIn("setInterval(async () => { if (!(await sign('personal-offered.js'))) location.replace(next); }, 5000);",
                      self.PAGE)

    def test_the_page_waits_for_the_offer_answer_then_goes_on(self):
        # single update (13 December 2026): a late answer must not send everyone to Work. The page waits for
        # thinclient-profile-ctl's "answer is in" sign at most offer_wait seconds, says so, and otherwise goes to Work
        # through the helper with late=1, so a later offer still brings the choice.
        go = self.PAGE[self.PAGE.index('async function go()'):self.PAGE.index('// P236: wait for the ERP')]
        self.assertLess(go.index('await offerAnswer()'), go.index("sign('personal-offered.js')"))
        wait = self.PAGE[self.PAGE.index('async function offerAnswer()'):self.PAGE.index('// P236: the two choices.')]
        self.assertIn("sign('personal-checked.js')", wait)
        self.assertIn("say('Getting your options', true);", wait)
        self.assertIn('Number(cfg.offer_wait)', wait)
        self.assertIn("offer_wait: 20", self.PAGE)
        self.assertIn("const WORK_LATE = 'http://127.0.0.1:8768/choose?profile=work&late=1';", self.PAGE)
        self.assertEqual(ctl_mod.CHECKED_NAME, 'personal-checked.js')   # the sign thinclient-profile-ctl writes

    def test_the_personal_notice_page(self):
        page = (RFS / 'usr/share/thinclient/personal/start.html').read_text(encoding='utf-8')
        self.assertIn('<title>Guest</title>', page)
        self.assertIn('<h1>Guest</h1>', page)
        self.assertIn('<strong>Nothing is saved on this PC.</strong>', page)
        self.assertIn('<p>Press <strong>End</strong> when you finish.</p>', page)    # its last line
        shown = page[page.index('<main>'):]
        self.assertNotIn('Personal', shown)
        self.assertNotIn('recorded', page, 'P236 follow-up: no notice that time or use is recorded')


# ---------- the session log ----------

class Clock:
    def __init__(self, now=1_800_000_000):
        self.now = now

    def __call__(self):
        return self.now


class SessionLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.log = tcsession.Log(self.tmp.name, self.clock)

    def test_begin_beat_end_and_one_beat_per_session(self):
        self.log.begin(SID, TICKET, 'work', 'ana@example.com')
        for _ in range(3):
            self.clock.now += 300
            self.log.beat(SID)
        self.assertEqual([e['kind'] for e in self.log.queue], ['start', 'beat'])
        self.assertTrue(self.log.end(SID, 'sign-out'))
        self.assertFalse(self.log.end(SID, 'sign-out'))          # an end only once
        self.assertEqual(self.log.queue[-1], {'sid': SID, 'ticket': TICKET, 'kind': 'end',
                                              'at': self.clock.now, 'reason': 'sign-out'})
        self.log.begin(SID2, TICKET, 'work')
        self.log.end(SID2, 'weird')
        self.assertEqual(self.log.queue[-1]['reason'], 'unknown')

    def test_every_end_reason(self):
        for i, reason in enumerate(tcsession.REASONS):
            sid = f'{i:032x}'
            self.log.begin(sid, TICKET, 'personal')
            self.log.end(sid, reason)
        self.assertEqual([e['reason'] for e in self.log.queue if e['kind'] == 'end'], list(tcsession.REASONS))

    def test_resend_after_a_cut_connection_without_duplicates(self):
        self.log.begin(SID, TICKET, 'work')
        self.log.end(SID, 'sign-out')
        received = []
        up = {'on': False}

        def post(event):
            if not up['on']:
                return 'retry', None
            received.append((event['sid'], event['kind']))
            return 'ok', {}
        self.assertEqual(self.log.send(post), (0, {}))           # the connection is cut: nothing lost
        self.assertEqual(len(self.log.queue), 2)
        again = tcsession.Log(self.tmp.name, self.clock)          # kept across a restart of the service
        self.assertEqual(len(again.queue), 2)
        up['on'] = True
        self.assertEqual(again.send(post)[0], 2)
        self.assertEqual(again.send(post)[0], 0)                  # sent once, never again
        self.assertEqual(received, [(SID, 'start'), (SID, 'end')])

    def test_a_refused_event_is_dropped_and_the_rest_goes_on(self):
        self.log.begin(SID, TICKET, 'work')
        self.log.begin(SID2, TICKET, 'work')
        outcomes = iter([('drop', None), ('ok', {'x': 1})])
        sent, policies = self.log.send(lambda e: next(outcomes))
        self.assertEqual((sent, policies), (2, {SID2: {'x': 1}}))

    def test_sessions_left_open_end_as_unknown_at_their_last_beat(self):
        self.log.begin(SID, TICKET, 'personal')
        self.clock.now += 300
        self.log.beat(SID)
        last = self.clock.now
        self.clock.now += 5000                                     # the power went; the next start
        nxt = tcsession.Log(self.tmp.name, self.clock)
        nxt.left_open()
        end = [e for e in nxt.queue if e['kind'] == 'end'][0]
        self.assertEqual((end['reason'], end['at']), ('unknown', last))
        self.assertEqual(nxt.open, {})

    def test_the_queue_is_bounded_and_keeps_starts_and_ends(self):
        for i in range(tcsession.QUEUE_MAX + 20):
            sid = f'{i:032x}'
            self.log.begin(sid, TICKET, 'work')
            self.log.end(sid, 'sign-out')
        self.assertLessEqual(len(self.log.queue), tcsession.QUEUE_MAX)


class ErpCalls(unittest.TestCase):
    class Answer:
        def __init__(self, data):
            self.data = data

        def read(self, _n=-1):
            return json.dumps(self.data).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def test_post_event(self):
        seen = []

        def opener(request, timeout):
            seen.append((request.full_url, json.loads(request.data), request.get_method()))
            return self.Answer({'message': {'ok': True, 'policy': {'idle_minutes': 7}}})
        event = {'sid': SID, 'ticket': TICKET, 'kind': 'end', 'at': 5, 'reason': 'idle'}
        self.assertEqual(tcsession.post_event(ORIGIN, event, opener=opener), ('ok', {'idle_minutes': 7}))
        url, body, method = seen[0]
        self.assertTrue(url.endswith('thinclient_sessions.api.event'))
        self.assertEqual((body, method), ({'ticket': TICKET, 'kind': 'end', 'at': 5, 'reason': 'idle'}, 'POST'))
        self.assertNotIn('sid', body)                                    # the ticket names the session

        import urllib.error

        def refused(code):
            def opener(request, timeout):
                raise urllib.error.HTTPError(request.full_url, code, 'x', {}, None)
            return opener
        self.assertEqual(tcsession.post_event(ORIGIN, event, opener=refused(403))[0], 'drop')
        self.assertEqual(tcsession.post_event(ORIGIN, event, opener=refused(502))[0], 'retry')
        self.assertEqual(tcsession.post_event(ORIGIN, event, opener=refused(429))[0], 'retry')

        def down(request, timeout):
            raise OSError('no route')
        self.assertEqual(tcsession.post_event(ORIGIN, event, opener=down)[0], 'retry')
        self.assertEqual(tcsession.post_event('', event)[0], 'retry')

    def test_get_offer_says_no_unless_the_erp_says_yes(self):
        ok = lambda r, timeout: self.Answer({'message': {'personal': True, 'until': 99}})   # noqa: E731
        self.assertEqual(tcsession.get_offer(ORIGIN, 'tc-1', 'UTC', opener=ok),   # P394: and the proof switch
                         {'personal': True, 'until': 99, 'answered': True, 'ticket_proof': 'off'})
        odd = lambda r, timeout: self.Answer({'message': {'personal': 'yes', 'until': True}})   # noqa: E731
        self.assertEqual(tcsession.get_offer(ORIGIN, 'tc-1', 'UTC', opener=odd),
                         {'personal': False, 'until': None, 'answered': True, 'ticket_proof': 'off'})

        def down(request, timeout):
            raise OSError('down')
        self.assertEqual(tcsession.get_offer(ORIGIN, 'tc-1', 'UTC', opener=down),
                         {'personal': False, 'until': None, 'answered': False})   # the start page keeps waiting

        def missing(request, timeout):     # an ERP without the call answers too: no waiting at every start
            import urllib.error
            raise urllib.error.HTTPError(request.full_url, 404, 'Not Found', {}, None)
        self.assertEqual(tcsession.get_offer(ORIGIN, 'tc-1', 'UTC', opener=missing),
                         {'personal': False, 'until': None, 'answered': True})
        self.assertTrue(tcsession.get_offer('', 'tc-1', 'UTC')['answered'])

    def test_device_name_and_time_zone(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, mac in (('lo', '00:00:00:00:00:00'), ('enp1s0', '52:54:00:ab:cd:ef'), ('wlan0', '11:22:33:44:55:66')):
                os.makedirs(os.path.join(tmp, 'net', name))
                Path(tmp, 'net', name, 'address').write_text(mac + '\n')
            self.assertEqual(tcsession.device_name('thinclient', os.path.join(tmp, 'net'), tmp), 'thinclient-abcdef')
            Path(tmp, 'weak-pc').write_text('')
            self.assertEqual(tcsession.device_name('tc', os.path.join(tmp, 'net'), tmp), 'tc-abcdef-weak')
            Path(tmp, 'timezone').write_text('Asia/Kolkata\n')
            self.assertEqual(tcsession.timezone(os.path.join(tmp, 'timezone')), 'Asia/Kolkata')
            Path(tmp, 'timezone').write_text('../../etc/passwd\n')
            self.assertEqual(tcsession.timezone(os.path.join(tmp, 'timezone')), 'UTC')


# ---------- the personal session, with a fake system ----------

class User:
    def __init__(self, uid):
        self.pw_uid, self.pw_gid = uid, uid


class FakeSystem:
    def __init__(self):
        self.personal, self.kiosk = User(1201), User(1000)
        self.calls, self.units, self.processes = [], set(), []

    def mount_tmpfs(self, path, size_mb, uid=0, gid=0, mode='0755'):
        os.makedirs(path, exist_ok=True)
        self.calls.append(('mount', size_mb))
        return True

    def umount(self, path):
        self.calls.append(('umount',))

    def start(self, unit):
        self.calls.append(('start', unit))
        self.units.add(unit)
        if unit == ctl_mod.UNIT:
            self.processes = ['4242']
        return True

    def stop(self, unit):
        self.calls.append(('stop', unit))
        self.units.discard(unit)

    def active(self, unit):
        return unit in self.units

    def unfirewall(self):
        self.calls.append(('unfirewall',))
        self.rules = None

    def kill_user(self):
        self.calls.append(('kill',))
        self.processes = []
        return True

    def firewall(self, ports, v4, v6):
        self.calls.append(('firewall', tuple(ports), tuple(v4), tuple(v6)))
        self.rules = tcpersonal.firewall_rules(self.personal.pw_uid, ports, v4, v6)
        return True

    def resolve(self, hosts):
        return ['203.0.113.20', '10.0.0.5'] if 'desk.example.com' in hosts else []

    def restart_kiosk(self, delay=0):
        self.calls.append(('restart-kiosk', delay))


class FakeWindow(tcwindow.Compositor):
    name, supports_web = 'fake', True

    def __init__(self):
        self.events = []

    def sandbox_socket(self, path, gid):
        return None

    def show_personal(self):
        self.events.append('show')

    def end_personal(self):
        self.events.append('end')


class CtlCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        (t / 'company-hosts').write_text('desk.example.com\nsso.example.org\n')
        (t / 'desk-url').write_text(DESK + '\n')
        (t / 'source.json').write_text('{"url": "https://settings.example.net/tc/settings.json"}')
        ctl_mod.DESK_URL, ctl_mod.SETTINGS_SOURCE = str(t / 'desk-url'), str(t / 'source.json')
        self.clock = Clock()
        self.system, self.window = FakeSystem(), FakeWindow()
        self.posted, self.answers = [], {}
        self.erp_up = True
        self.offer = {'personal': True, 'until': None}

        def post(event):
            if not self.erp_up:
                return 'retry', None
            self.posted.append((event['kind'], event.get('reason')))
            if event['kind'] in ('start', 'beat') and event['sid'] in self.answers:
                return 'ok', self.answers[event['sid']]
            return 'ok', {}
        self.log = tcsession.Log(str(t / 'sessions'), self.clock)
        self.ctl = ctl_mod.Ctl(self.system, self.window, self.log, clock=self.clock, post=post,
                               offer=lambda: dict(self.offer), base=str(t / 'personal'),
                               settings_path=str(t / 'none.json'), company_path=str(t / 'company-hosts'),
                               offer_sign=str(t / 'pages' / 'personal-offered.js'), device='thinclient-abcdef',
                               zone='Asia/Kolkata')
        self.ctl.send = lambda force=False: ctl_mod.Ctl.send(self.ctl, force=True)
        self.ctl.spawn = lambda call: call()
        self.ctl.refresh_offer()

    def personal(self, sid=SID, **policy):
        self.answers[sid] = dict({'allowed': True, 'idle_minutes': 10, 'ends_at': None, 'extensions_allowed': [],
                                  'extensions_blocked': []}, **policy)
        self.ctl.choose('personal')
        return self.ctl.begin(sid, TICKET, 'personal', 'ana@example.com')


class Choice(CtlCase):
    def test_the_sign_and_the_choice_follow_the_offer(self):
        sign = Path(self.ctl.offer_sign)
        self.assertTrue(sign.exists())
        self.assertEqual(self.ctl.choose('personal'), {'chosen': 'personal',
                                                       'next': 'https://desk.example.com/?thinclient=1'})
        self.offer = {'personal': False, 'until': None}
        self.ctl.refresh_offer()
        self.assertFalse(sign.exists())                              # the start page goes straight to the Desk
        self.assertEqual(self.ctl.choose('personal')['chosen'], 'work')
        self.assertFalse(self.ctl.status()['offered'])
        with self.assertRaises(tcweb.CtlError):
            self.ctl.choose('admin')

    def test_the_pick_is_logged_with_the_profile_only(self):
        lines = []
        with mock.patch.object(ctl_mod, 'log', lines.append):
            self.ctl.choose('work')
            self.ctl.choose('personal')
            self.ctl.choose('work', late=True)
        picks = [line for line in lines if line.startswith('the start page')]
        self.assertEqual(picks, ['the start page chose work', 'the start page chose personal',
                                     'the start page chose work (late)'])
        for line in picks:          # no person, site, device, address or session in it
            self.assertNotRegex(line, r'@|thinclient-|https?:|\d|' + SID)
        # only the kind: whatever else the choice could ever hold is logged as "other"
        self.assertEqual([ctl_mod.pick_kind(k) for k in ('work', 'personal')], ['work', 'personal'])
        for other in ('ana@example.com', 'www.example.org', 'Ana Example', '', None):
            self.assertEqual(ctl_mod.pick_kind(other), 'other')

    def test_every_kiosk_start_asks_for_the_offer_again(self):
        sign = Path(self.ctl.offer_sign)
        self.assertTrue(sign.exists())
        self.offer = {'personal': False, 'until': None}         # the hours began since the last minute's answer
        self.ctl.kiosk_start()
        self.assertFalse(sign.exists())

    def test_the_answer_sign_follows_each_kiosk_start(self):
        checked = Path(self.ctl.checked_sign)
        self.assertTrue(checked.exists())                     # answered at setUp
        self.offer = {'personal': True, 'until': None, 'answered': False}
        self.ctl.kiosk_start()                                # a new start page: it waits for a new answer
        self.assertFalse(checked.exists())
        self.assertFalse(self.ctl.answered)
        self.offer = {'personal': True, 'until': None, 'answered': True}
        self.ctl.refresh_offer()
        self.assertTrue(checked.exists())
        self.assertIn('TC_PERSONAL_CHECKED', checked.read_text(encoding='utf-8'))

    def late_start(self):
        """A kiosk start whose offer answer does not come in time: the page goes on to Work with late=1."""
        self.offer = {'personal': False, 'until': None, 'answered': False}
        self.ctl.kiosk_start()
        self.system.calls.clear()
        self.assertEqual(self.ctl.choose('work', late=True)['chosen'], 'work')
        self.assertTrue(self.ctl.late)

    def restarts(self):
        return [c for c in self.system.calls if c[0] == 'restart-kiosk']

    def test_a_late_offer_brings_the_choice_while_nobody_has_signed_in(self):
        self.late_start()
        self.offer = {'personal': False, 'until': None, 'answered': False}
        self.ctl.refresh_offer()                              # still no answer: nothing happens
        self.assertEqual(self.restarts(), [])
        self.offer = {'personal': True, 'until': None, 'answered': True}
        self.ctl.refresh_offer()
        self.assertEqual(self.restarts(), [('restart-kiosk', 0)])   # the start page comes back with the choice
        self.assertFalse(self.ctl.late)
        self.ctl.refresh_offer()                              # once only
        self.assertEqual(len(self.restarts()), 1)

    def test_a_late_answer_without_personal_changes_nothing(self):
        self.late_start()
        self.offer = {'personal': False, 'until': None, 'answered': True}
        self.ctl.refresh_offer()
        self.assertEqual(self.restarts(), [])
        self.assertFalse(self.ctl.late)

    def test_a_late_offer_never_interrupts_a_work_session(self):
        self.late_start()
        self.ctl.begin(SID, TICKET, 'work', 'ana@example.com')   # signed in to Work meanwhile
        self.offer = {'personal': True, 'until': None, 'answered': True}
        self.ctl.refresh_offer()
        self.assertEqual(self.restarts(), [])
        self.assertEqual(self.ctl.status()['current']['profile'], 'work')

    def test_an_answer_just_before_the_late_choice_still_brings_it(self):
        self.offer = {'personal': True, 'until': None, 'answered': True}
        self.ctl.kiosk_start()                                # answered (offered) just as the page gave up
        self.system.calls.clear()
        self.ctl.choose('work', late=True)
        self.assertFalse(self.ctl.late)
        self.assertEqual(self.restarts(), [('restart-kiosk', 2)])
        self.system.calls.clear()
        self.ctl.choose('work')                               # a plain choice of Work: no restart
        self.assertEqual(self.restarts(), [])

    def test_an_offer_that_ran_out_counts_as_none(self):
        self.offer = {'personal': True, 'until': self.clock.now + 60}
        self.ctl.refresh_offer()
        self.assertTrue(self.ctl.status()['offered'])
        self.clock.now += 61
        self.assertFalse(self.ctl.status()['offered'])

    def test_status_carries_what_the_desk_needs(self):
        st = self.ctl.status()
        self.assertEqual(set(st), {'available', 'device', 'was', 'tz', 'chosen', 'offered', 'current', 'next_id',
                                   'personal'})   # was: P394
        self.assertEqual((st['device'], st['tz'], st['current']), ('thinclient-abcdef', 'Asia/Kolkata', None))
        self.assertRegex(st['next_id'], r'^[0-9a-f]{32}$')


class WorkSessions(CtlCase):
    def test_work_is_logged_and_ends_at_sign_out(self):
        self.ctl.choose('work')
        self.ctl.begin(SID, TICKET, 'work', 'ana@example.com')
        self.assertEqual(self.ctl.status()['current'], {'session_id': SID, 'profile': 'work',
                                                        'user': 'ana@example.com'})
        self.assertNotEqual(self.ctl.status()['next_id'], SID)
        self.ctl.end('sign-out')
        self.assertEqual(self.posted, [('start', None), ('end', 'sign-out')])
        # Personal offered: the start screen comes back for the next person, a moment later
        self.assertIn(('restart-kiosk', ctl_mod.RESTART_AFTER_SIGNOUT), self.system.calls)

    def test_without_personal_a_work_sign_out_changes_nothing_else(self):
        self.offer = {'personal': False, 'until': None}
        self.ctl.refresh_offer()
        self.ctl.begin(SID, TICKET, 'work')
        self.ctl.end('sign-out')
        self.assertFalse([c for c in self.system.calls if c[0] == 'restart-kiosk'])

    def test_beats_restart_and_a_new_person_without_sign_out(self):
        self.ctl.begin(SID, TICKET, 'work', 'ana@example.com')
        self.clock.now += tcsession.BEAT_SECONDS
        self.ctl.tick()
        self.ctl.send()
        self.assertIn(('beat', None), self.posted)
        self.ctl.begin(SID2, TICKET, 'work', 'ben@example.com')      # the Desk ended elsewhere
        self.assertIn(('end', 'unknown'), self.posted)
        self.ctl.kiosk_start()
        self.ctl.send()
        self.assertEqual(self.posted[-1], ('end', 'restart'))

    def test_the_same_session_twice_is_one_session(self):
        self.ctl.begin(SID, TICKET, 'work')
        self.ctl.begin(SID, TICKET, 'work')
        self.assertEqual(self.posted.count(('start', None)), 1)

    def test_bad_requests(self):
        for args in (('x', TICKET, 'work'), (SID, 'not-a-ticket', 'work'), (SID, TICKET, 'admin')):
            with self.assertRaises(tcweb.CtlError):
                self.ctl.begin(*args)
        with self.assertRaises(tcweb.CtlError):
            self.ctl.end('because')


def spawn_kept(threads, call):
    """The control's spawn in a test with real threads, each kept so the test can wait for it."""
    thread = threading.Thread(target=call, daemon=True)
    threads.append(thread)
    thread.start()


def join_kept(threads, seconds=5):
    """Wait for every kept thread, also those started while waiting."""
    while threads:
        threads.pop(0).join(seconds)


class PersonalSessions(CtlCase):
    def test_start_the_seal_and_the_policy(self):
        self.assertEqual(self.personal(extensions_allowed=['a' * 32])['profile'], 'personal')
        self.assertEqual(self.window.events, ['show'])
        self.assertIn(('start', ctl_mod.DNS_UNIT), self.system.calls)
        self.assertIn(('start', ctl_mod.UNIT), self.system.calls)
        fw = [c for c in self.system.calls if c[0] == 'firewall'][0]
        self.assertEqual(fw[1:], ((80, 443), ('203.0.113.20',), ()))   # the company's public address; 10/8 anyway
        session = Path(self.ctl.session)
        policy = json.loads((session / 'policy' / 'personal.json').read_text())
        for host in ('desk.example.com', 'sso.example.org', 'settings.example.net'):
            self.assertIn(host, policy['URLBlocklist'])
        self.assertEqual(policy['ExtensionInstallBlocklist'], ['*'])
        # items 177-177c: our one-window extension stays allowed under the admin's "only these"
        self.assertEqual(policy['ExtensionInstallAllowlist'], ['a' * 32, tcpersonal.ONE_WINDOW_ID])
        self.assertEqual((policy['BrowserSignin'], policy['DnsOverHttpsMode']), (1, 'off'))
        for gtk in ('gtk-3.0', 'gtk-4.0'):      # the window's own buttons in a fixed order, End over them
            self.assertEqual((session / 'home' / '.config' / gtk / 'settings.ini').read_text(),
                             '[Settings]\ngtk-decoration-layout=:minimize,maximize,close\n')
        self.assertEqual(self.ctl.status()['personal']['scale'], 1.25)   # End's size follows the browser's scale
        self.assertTrue((session / 'policy' / 'zz-ca.json').exists())    # the image's extra policy
        env = (session / 'env').read_text()
        self.assertIn('--lang=de-DE', env)
        self.assertIn('--force-device-scale-factor=1.25', env)
        self.assertIn('--class=thinclient-personal', env)
        self.assertIn('--load-extension=/usr/share/thinclient/personal-extension', env)
        self.assertIn('--disable-features=DisableLoadExtensionCommandLineSwitch', env)
        self.assertNotIn('--app', env)                                     # a normal window: tabs, address bar
        names = Path(self.ctl.base, 'company-names').read_text().split()
        self.assertIn('desk.example.com', names)
        self.assertEqual(self.ctl.status()['chosen'], 'work')              # the next start is Work again

    def test_nothing_opens_without_the_erp(self):
        self.erp_up = False
        with self.assertRaises(tcweb.CtlError) as e:
            self.personal()
        self.assertEqual(e.exception.code, 'no-answer')
        self.assertNotIn(('start', ctl_mod.UNIT), self.system.calls)
        self.assertEqual(self.log.open, {})

    def test_not_offered_or_not_allowed_or_busy(self):
        self.offer = {'personal': False, 'until': None}
        self.ctl.refresh_offer()
        with self.assertRaises(tcweb.CtlError) as e:
            self.personal()
        self.assertEqual(e.exception.code, 'not-offered')
        self.assertEqual(e.exception.message, 'Guest is off on this computer.')     # the agreed Guest texts
        self.offer = {'personal': True, 'until': self.clock.now - 1}               # restricted hours began
        self.ctl.refresh_offer()
        with self.assertRaises(tcweb.CtlError) as e:
            self.personal()
        self.assertEqual((e.exception.code, e.exception.message), ('not-offered', 'Guest is closed at this hour.'))
        self.offer = {'personal': True, 'until': None}
        self.ctl.refresh_offer()
        with self.assertRaises(tcweb.CtlError) as e:
            self.personal(allowed=False)
        self.assertEqual(e.exception.code, 'not-allowed')
        self.assertEqual(e.exception.message, 'Guest is not open to you. Ask your administrator.')
        self.personal(SID2)
        with self.assertRaises(tcweb.CtlError) as e:
            self.personal('c' * 32)
        self.assertEqual(e.exception.code, 'busy')

    def assert_wiped(self, reason):
        self.assertIsNone(self.ctl.personal)
        self.assertEqual(self.system.processes, [])                       # no process of the personal user
        self.assertFalse(Path(self.ctl.session).exists())
        self.assertIn(('stop', ctl_mod.DNS_UNIT), self.system.calls)
        self.assertIn(('unfirewall',), self.system.calls)                  # its firewall table is gone too
        self.assertEqual(self.window.events[-1], 'end')
        self.assertIn(('restart-kiosk', 0), self.system.calls)            # the start screen again
        self.ctl.send()
        self.assertEqual(self.posted[-1], ('end', reason))

    def test_end_over_the_tab_row(self):
        self.personal()
        self.assertEqual(self.ctl.dispatch(1000, {'verb': 'personal-end'}), {'ended': True})
        self.assert_wiped('sign-out')

    def test_end_personal_is_refused_while_the_screen_is_locked(self):
        self.personal()
        self.ctl.lock_state = os.path.join(self.tmp.name, 'locked')
        with open(self.ctl.lock_state, 'w', encoding='utf-8') as handle:
            handle.write('{"pid": 4242}')
        ends = self.ctl.ends
        with self.assertRaises(ctl_mod.CtlError) as caught:
            self.ctl.dispatch(1000, {'verb': 'personal-end'})
        self.assertEqual((caught.exception.code, caught.exception.status), ('locked', 409))
        self.assertNotIn(('restart-kiosk', 0), self.system.calls)        # the session is kept
        self.assertEqual(self.ctl.ends, ends)                            # refused before anything is counted
        os.unlink(self.ctl.lock_state)
        self.assertEqual(self.ctl.dispatch(1000, {'verb': 'personal-end'}), {'ended': True})
        self.assert_wiped('sign-out')

    def test_its_last_window_closed(self):
        self.personal()
        self.system.units.discard(ctl_mod.UNIT)
        self.ctl.tick()
        self.assert_wiped('sign-out')

    def test_idle_counts_from_the_last_input(self):
        self.answers[SID] = None
        self.personal(idle_minutes=2)
        self.ctl.seat(True, 30)
        self.clock.now += 89
        self.ctl.tick()
        self.assertIsNotNone(self.ctl.personal)                           # 119 seconds: not yet
        self.ctl.seat(False)                                              # someone is back
        self.clock.now += 100
        self.ctl.seat(True, 30)
        self.clock.now += 89
        self.ctl.tick()
        self.assertIsNotNone(self.ctl.personal)
        self.clock.now += 2
        self.ctl.tick()
        self.assert_wiped('idle')

    def test_idle_ends_a_session_begun_while_the_seat_was_idle(self):
        # 28 December 2026: swayidle says "idle" once; a session begun without input after it must still end for idleness
        self.ctl.seat(True, 30)
        self.answers[SID] = None
        self.personal(idle_minutes=2)
        self.clock.now += 119
        self.ctl.tick()
        self.assertIsNotNone(self.ctl.personal)                           # counted from the start: not yet
        self.clock.now += 2
        self.ctl.tick()
        self.assert_wiped('idle')

    def test_an_idle_seat_does_not_outlive_a_kiosk_restart(self):
        # 28 December 2026: the new swayidle sends nothing in its first 30 s; a stale "idle" must not end the next Guest
        self.ctl.seat(True, 30)
        self.ctl.kiosk_start()
        self.answers[SID] = None
        self.personal(idle_minutes=2)
        self.clock.now += 10 * 60
        self.ctl.tick()
        self.assertIsNotNone(self.ctl.personal)                           # in use all along: no further seat call
        self.ctl.seat(True, 30)                                           # now really idle
        self.clock.now += 91
        self.ctl.tick()
        self.assert_wiped('idle')

    def test_idle_is_kept_within_its_range(self):
        self.assertEqual(ctl_mod.clamp_idle(1), 2)
        self.assertEqual(ctl_mod.clamp_idle(90), 60)
        self.assertEqual(ctl_mod.clamp_idle('5'), 10)

    def test_restricted_hours_beginning_warn_five_minutes_then_wipe(self):
        ends = self.clock.now + 900
        self.personal(ends_at=ends, end_reason='restricted-hours', warn_seconds=300)
        self.assertFalse(self.ctl.status()['personal']['warning'])
        self.clock.now = ends - 301
        self.ctl.tick()
        self.assertFalse(self.ctl.status()['personal']['warning'])
        self.clock.now = ends - 300
        self.ctl.tick()
        state = self.ctl.status()['personal']
        self.assertEqual((state['warning'], state['left'], state['reason']), (True, 300, 'restricted-hours'))
        self.assertEqual(end_mod.label(state), 'End (5 min)')         # 177c: End counts down
        self.clock.now = ends - 61
        self.ctl.tick()
        self.assertEqual(end_mod.label(self.ctl.status()['personal']), 'End (2 min)')
        self.clock.now = ends - 1
        self.ctl.tick()
        self.assertIsNotNone(self.ctl.personal)
        self.clock.now = ends
        self.ctl.tick()
        self.assert_wiped('restricted-hours')

    def test_a_short_session_warns_one_minute_then_wipes(self):
        ends = self.clock.now + 300
        self.personal(ends_at=ends, end_reason='short-session', warn_seconds=60)
        self.clock.now = ends - 61
        self.ctl.tick()
        self.assertFalse(self.ctl.status()['personal']['warning'])
        self.clock.now = ends - 60
        self.ctl.tick()
        state = self.ctl.status()['personal']
        self.assertEqual((state['warning'], state['reason']), (True, 'short-session'))
        self.assertEqual(end_mod.label(state), 'End (1 min)')
        self.clock.now = ends
        self.ctl.tick()
        self.assert_wiped('short-session')

    def test_the_planned_end_counts_on_a_clock_nobody_can_set(self):
        # Review of a6c7cf359 (SHOULD 4): the PC's own date and time do not move the end; it counts from the server's
        # "now" in the same answer, on the steady clock.
        steady = Clock()
        steady.now = 50
        self.ctl.steady = steady
        server_now = self.clock.now - 1000                               # the PC's clock is 1000 seconds ahead
        self.personal(ends_at=server_now + 900, end_reason='restricted-hours', warn_seconds=300, now=server_now)
        self.assertEqual(self.ctl.status()['personal']['left'], 900)
        self.clock.now += 5000                                           # someone sets the PC's clock forward
        self.ctl.tick()
        self.assertIsNotNone(self.ctl.personal)
        self.assertEqual(self.ctl.status()['personal']['left'], 900)
        steady.now += 600
        self.ctl.tick()
        self.assertEqual(end_mod.label(self.ctl.status()['personal']), 'End (5 min)')
        self.clock.now -= 9000                                           # and back
        steady.now += 299
        self.ctl.tick()
        self.assertIsNotNone(self.ctl.personal)
        steady.now += 1
        self.ctl.tick()
        self.assert_wiped('restricted-hours')

    def test_an_answer_without_the_servers_time_counts_on_the_pcs_clock(self):
        self.personal(ends_at=self.clock.now + 120, end_reason='short-session', warn_seconds=60)
        self.assertEqual(self.ctl.status()['personal']['left'], 120)
        self.clock.now += 120
        self.ctl.tick()
        self.assert_wiped('short-session')

    def test_status_and_end_are_answered_while_the_company_server_is_slow(self):
        # Review of a6c7cf359 (MUST 1): sending the log waits for the server outside the service's lock, so End's
        # status and its press are answered meanwhile (before, End heard nothing for 10 seconds and went away).
        self.personal()
        self.ctl.spawn = lambda call: threading.Thread(target=call, daemon=True).start()     # as in the service
        entered, release = threading.Event(), threading.Event()

        def slow(event):
            entered.set()
            release.wait(5)
            return 'retry', None
        self.ctl.post = slow
        self.log.beat(SID)
        sender = threading.Thread(target=ctl_mod.Ctl.send, args=(self.ctl,), kwargs={'force': True}, daemon=True)
        sender.start()
        self.assertTrue(entered.wait(2))
        answers = []
        asker = threading.Thread(target=lambda: answers.append(self.ctl.dispatch(1000, {'verb': 'status'})),
                                 daemon=True)
        asker.start()
        asker.join(1)
        self.assertEqual(len(answers), 1, 'the status waited for the company server')
        self.assertIsNotNone(answers[0]['personal'])
        ender = threading.Thread(target=lambda: answers.append(self.ctl.dispatch(1000, {'verb': 'personal-end'})),
                                 daemon=True)
        ender.start()
        ender.join(1)
        self.assertEqual(answers[-1], {'ended': True})
        release.set()
        sender.join(5)
        self.assertFalse(sender.is_alive())
        self.assertIsNone(self.ctl.personal)
        self.assertTrue(self.log.stuck)                                  # tried again later, nothing lost
        self.assertEqual([e['kind'] for e in self.log.queue][:1], ['beat'])

    def test_status_is_answered_while_the_start_is_sent(self):
        # The start of a Personal session waits for the company's server outside the lock too: the status (End, the
        # start page) is answered meanwhile, and the session opens on the answer.
        self.answers[SID] = {'allowed': True, 'idle_minutes': 10, 'ends_at': None, 'extensions_allowed': [],
                             'extensions_blocked': []}
        self.ctl.spawn = lambda call: threading.Thread(target=call, daemon=True).start()
        entered, release = threading.Event(), threading.Event()
        plain = self.ctl.post

        def slow(event):
            if event['kind'] == 'start':
                entered.set()
                release.wait(5)
            return plain(event)
        self.ctl.post = slow
        self.ctl.choose('personal')
        got = []
        starter = threading.Thread(target=lambda: got.append(self.ctl.begin(SID, TICKET, 'personal', 'a@example.com')),
                                   daemon=True)
        starter.start()
        self.assertTrue(entered.wait(2))
        answers = []
        asker = threading.Thread(target=lambda: answers.append(self.ctl.status()), daemon=True)
        asker.start()
        asker.join(1)
        self.assertEqual(len(answers), 1, 'the status waited for the start to be sent')
        self.assertIsNone(answers[0]['personal'])
        release.set()
        starter.join(5)
        self.assertEqual(got, [{'session_id': SID, 'profile': 'personal'}])
        self.assertIsNotNone(self.ctl.status()['personal'])

    def test_a_sign_out_while_the_start_waits_opens_nothing(self):
        # Review of 3cb4e2002 (MUST 1): a sign-out (the Desk's end, or End) while the start waits for the server ends
        # the session in the log; the server's yes then opens nothing in the name of somebody who has gone.
        for verb in ('end', 'personal-end'):
            sid = (SID[:-1] + ('1' if verb == 'end' else '2'))
            self.answers[sid] = {'allowed': True, 'idle_minutes': 10, 'ends_at': None, 'extensions_allowed': [],
                                 'extensions_blocked': []}
            self.ctl.spawn = lambda call: threading.Thread(target=call, daemon=True).start()
            entered, release = threading.Event(), threading.Event()
            plain = self.ctl.post

            def slow(event, entered=entered, release=release, plain=plain):
                if event['kind'] == 'start':
                    entered.set()
                    release.wait(5)
                return plain(event)
            self.ctl.post = slow
            self.ctl.choose('personal')
            errors = []

            def start(sid=sid, errors=errors):
                try:
                    self.ctl.begin(sid, TICKET, 'personal', 'a@example.com')
                except ctl_mod.CtlError as exc:
                    errors.append(exc.code)
            starter = threading.Thread(target=start, daemon=True)
            starter.start()
            self.assertTrue(entered.wait(2))
            answer = self.ctl.dispatch(1000, {'verb': verb, 'args': {'reason': 'sign-out'} if verb == 'end' else {}})
            self.assertEqual(answer, {'ended': True}, verb)
            release.set()
            starter.join(5)
            self.assertEqual(errors, ['busy'], verb)
            self.assertIsNone(self.ctl.personal, verb)
            self.assertNotIn(sid, self.log.open, verb)
            self.assertNotIn(ctl_mod.UNIT, self.system.units, verb)
            self.ctl.post = plain

    def test_a_sign_out_before_the_start_is_logged_opens_nothing(self):
        # Review of 6ff309265 (MUST): the start waits for send_lock behind a slow heartbeat, before anything of the
        # session is logged; a sign-out, End or kiosk start meanwhile refuses it when it goes on.
        for verb, uid in (('end', 1000), ('personal-end', 1000), ('kiosk-start', 0), ('work', None)):
            sid = SID[:-1] + {'end': '3', 'personal-end': '4', 'kiosk-start': '5', 'work': '7'}[verb]
            self.answers[sid] = {'allowed': True, 'idle_minutes': 10, 'ends_at': None, 'extensions_allowed': [],
                                 'extensions_blocked': []}
            spawned = []
            self.ctl.spawn = lambda call, spawned=spawned: spawn_kept(spawned, call)
            self.ctl.choose('personal')
            self.log.begin(SID[:-1] + '9', TICKET, 'work', 'b@example.com')   # something to send: a heartbeat
            entered, release = threading.Event(), threading.Event()
            plain = self.ctl.post

            def slow(event, entered=entered, release=release, plain=plain):
                if event['kind'] in ('start', 'beat') and not entered.is_set():
                    entered.set()
                    release.wait(5)
                return plain(event)
            self.ctl.post = slow
            sender = threading.Thread(target=ctl_mod.Ctl.send, args=(self.ctl,), kwargs={'force': True}, daemon=True)
            sender.start()
            self.assertTrue(entered.wait(2), verb)
            errors = []

            def start(sid=sid, errors=errors):
                try:
                    self.ctl.begin(sid, TICKET, 'personal', 'a@example.com')
                except ctl_mod.CtlError as exc:
                    errors.append(exc.code)
            starter = threading.Thread(target=start, daemon=True)
            starter.start()
            time.sleep(0.2)                                  # it waits for send_lock: nothing logged yet
            self.assertNotIn(sid, self.log.open, verb)
            if verb == 'work':      # the page's helper gave up on the Guest start; the person went on to Work
                work_sid = SID[:-1] + '8'
                self.ctl.begin(work_sid, TICKET, 'work', 'a@example.com')
            else:
                self.ctl.dispatch(uid, {'verb': verb, 'args': {'reason': 'sign-out'} if verb == 'end' else {}})
            release.set()
            sender.join(5)
            starter.join(5)
            self.assertEqual(errors, ['busy'], verb)
            if verb == 'work':      # the late Guest start did not close Work
                self.assertIn(work_sid, self.log.open)
            self.assertIsNone(self.ctl.personal, verb)
            self.assertNotIn(sid, self.log.open, verb)
            self.assertNotIn(ctl_mod.UNIT, self.system.units, verb)
            # a send this pass spawned (End's, the refusal's) still waiting for send_lock would send the next pass's
            # heartbeat with the plain post before its slow one is in place, and that pass's sender would find nothing
            # (GitHub's run 52457238594): every one has ended before the next pass
            join_kept(spawned)
            self.ctl.post = plain
            for other in list(self.log.open):
                self.log.end(other, 'sign-out')

    def test_a_sign_out_during_a_start_is_a_sign_out(self):
        # Review of 6ff309265 (SHOULD): ending a waiting start still does what a Work sign-out does: the Desk counts
        # as signed out (power-off and Switch off do not wait) and the start screen comes back.
        self.ctl.desk_seen = True
        sid = SID[:-1] + '6'
        self.log.begin(sid, TICKET, 'personal', 'a@example.com')          # as during a waiting start
        self.system.calls.clear()
        self.assertEqual(self.ctl.end('sign-out'), {'ended': True})
        self.assertFalse(self.ctl.desk_seen)
        self.assertNotIn(sid, self.log.open)
        self.assertIn(('restart-kiosk', ctl_mod.RESTART_AFTER_SIGNOUT), self.system.calls)

    def test_the_plan_from_an_answer(self):
        self.assertEqual(tcpersonal.plan({'ends_at': 50}), (50, 'restricted-hours', 300))
        self.assertEqual(tcpersonal.plan({'ends_at': 50, 'end_reason': 'short-session'}), (50, 'short-session', 60))
        self.assertEqual(tcpersonal.plan({'ends_at': 50, 'end_reason': 'odd', 'warn_seconds': 5}),
                         (50, 'restricted-hours', 30))
        self.assertEqual(tcpersonal.plan({'ends_at': True}), (None, None, None))
        self.assertEqual(tcpersonal.plan(None), (None, None, None))

    def test_a_later_answer_moves_the_end(self):
        self.personal(ends_at=self.clock.now + 600)
        self.answers[SID] = dict(self.answers[SID], ends_at=self.clock.now + 7200)
        self.clock.now += tcsession.BEAT_SECONDS
        self.ctl.tick()
        self.ctl.send()
        self.assertEqual(self.ctl.personal['ends_at'], self.clock.now - tcsession.BEAT_SECONDS + 7200)
        self.answers[SID] = dict(self.answers[SID], ends_at=None)       # restricted hours removed
        self.clock.now += tcsession.BEAT_SECONDS
        self.ctl.tick()
        self.ctl.send()
        self.assertIsNone(self.ctl.personal['ends_at'])

    def test_turned_off_or_blocked_while_open(self):
        self.personal()
        self.answers[SID] = {'allowed': False, 'ends_at': None}
        self.clock.now += tcsession.BEAT_SECONDS
        self.ctl.tick()
        self.ctl.send()
        self.assert_wiped('sign-out')

    def test_restart_and_shutdown(self):
        self.personal()
        self.ctl.dispatch(0, {'verb': 'kiosk-start'})
        self.assertIsNone(self.ctl.personal)
        self.ctl.send()
        self.assertEqual(self.posted[-1], ('end', 'restart'))
        with self.assertRaises(tcweb.CtlError):
            self.ctl.dispatch(1000, {'verb': 'stop'})                     # root only

    def test_the_work_ticket_for_the_localsend_reports_is_root_only(self):
        """P311: the LocalSend service (root) reports transfers with the open Work session's ticket."""
        self.assertEqual(self.ctl.dispatch(0, {'verb': 'work-ticket'}), {})
        self.ctl.begin(SID, TICKET, 'work', 'ana@example.com')
        self.assertEqual(self.ctl.dispatch(0, {'verb': 'work-ticket'}),
                         {'session_id': SID, 'ticket': TICKET, 'user': 'ana@example.com', 'device': 'thinclient-abcdef'})
        with self.assertRaises(tcweb.CtlError):
            self.ctl.dispatch(1000, {'verb': 'work-ticket'})              # never the kiosk user

    def test_an_image_without_sway_never_opens_personal(self):
        self.ctl.window = tcwindow.Cage()
        with self.assertRaises(tcweb.CtlError) as e:
            self.personal()
        self.assertEqual(e.exception.code, 'not-available')


# ---------- the seal ----------

class Seal(unittest.TestCase):
    def test_the_firewall_rule(self):
        rules = tcpersonal.firewall_rules(1201, [80, 443], ['203.0.113.20'], ['2001:db8::20'])
        self.assertIn('table inet thinclient_personal {', rules)
        self.assertIn('meta skuid 1201 jump guard', rules)          # only the personal user's own packets
        self.assertNotIn('skuid !=', rules)                            # socketless answers (a reject's ICMP) pass
        self.assertIn('meta skuid 1201 ip daddr 127.0.0.53 udp dport 53 dnat ip to 127.0.0.1:5353', rules)
        self.assertIn('ip daddr 127.0.0.1 udp dport 5353 accept', rules)
        self.assertIn('ip daddr @company_v4 reject', rules)
        self.assertIn('ip6 daddr @company_v6 reject', rules)
        self.assertIn('oifname "tailscale0" reject', rules)
        self.assertTrue(rules.rstrip().endswith('}'))
        lines = [line.strip() for line in rules.splitlines()]
        out = lines[lines.index('chain guard {'):]
        self.assertLess(out.index('ip daddr @no_v4 reject with icmpx admin-prohibited'),
                        out.index('tcp dport { 80, 443 } accept'))
        self.assertEqual(out[out.index('udp dport { 80, 443 } accept') + 1], 'reject with icmpx admin-prohibited')

    def test_what_it_never_reaches(self):
        company = ['203.0.113.20']
        for address in ('10.1.2.3', '192.168.1.10', '172.16.0.1', '169.254.1.1', '100.100.100.100', '127.0.0.1',
                        'fd7a:115c:a1e0::1', 'fe80::1', '203.0.113.20'):
            self.assertTrue(tcpersonal.blocked_for_personal(address, company), address)
        self.assertFalse(tcpersonal.blocked_for_personal('203.0.113.10', company))
        self.assertEqual(tcpersonal.split_addresses(['10.0.0.5', '203.0.113.20', 'x', '2001:db8::1']),
                         (['203.0.113.20'], ['2001:db8::1']))

    def test_the_policy(self):
        s = {'language': 'en-US', 'display_scale': 1.0, 'personal': {'extension_sources': ['https://ext.example.net/*']}}
        p = tcpersonal.policy(s, {'extensions_blocked': ['b' * 32, 'not-an-id']}, ['desk.example.com'])
        self.assertEqual(p['ExtensionInstallBlocklist'], ['b' * 32])
        self.assertNotIn('ExtensionInstallAllowlist', p)
        # our one-window extension is never on a blocklist
        p2 = tcpersonal.policy(s, {'extensions_blocked': [tcpersonal.ONE_WINDOW_ID, 'b' * 32]}, [])
        self.assertEqual(p2['ExtensionInstallBlocklist'], ['b' * 32])
        self.assertEqual(p['ExtensionInstallSources'], ['https://ext.example.net/*'])
        self.assertIn('desk.example.com', p['URLBlocklist'])
        self.assertEqual((p['PrintingEnabled'], p['FullscreenAllowed'], p['BlockExternalExtensions']),
                         (False, False, True))
        self.assertNotIn('ExtensionInstallBlocklist', tcpersonal.policy(s, {}, []))   # by default every extension

    def test_the_block_list(self):
        names = tcpersonal.parse_list('# c\n0.0.0.0 casino.example\n0.0.0.0 0.0.0.0\n127.0.0.1 localhost\n'
                                      'bad.example.org # x\n0.0.0.0 not_a..name\n')
        self.assertEqual(names, {'casino.example', 'bad.example.org'})
        bl = tcpersonal.Blocklist(names)
        self.assertTrue(bl.blocked('casino.example'))
        self.assertTrue(bl.blocked('www.Casino.Example.'))                 # subdomains too
        self.assertFalse(bl.blocked('notcasino.example'))
        self.assertFalse(bl.blocked('example'))

    def test_the_block_list_tool(self):
        lock = blocklist_mod.load_lock()
        self.assertEqual({f['category'] for f in lock['files']}, set(tcpersonal.CATEGORIES))
        self.assertTrue(all(f['licence'] in blocklist_mod.LICENCES for f in lock['files']))
        self.assertFalse([f for f in lock['files'] if 'mvps' in f['path'] or 'someonewhocares' in f['path']])
        with tempfile.TemporaryDirectory() as tmp:
            bad = dict(lock, files=[dict(lock['files'][0], licence='CC-BY-NC-SA-4.0')])
            Path(tmp, 'lock.json').write_text(json.dumps(bad))
            with self.assertRaises(SystemExit):
                blocklist_mod.load_lock(Path(tmp, 'lock.json'))
            src = Path(tmp, 'src')
            for f in lock['files']:
                (src / f['path']).parent.mkdir(parents=True, exist_ok=True)
                (src / f['path']).write_text('0.0.0.0 x.example\n')
            with self.assertRaises(SystemExit):                                # a file that is not the pinned one
                blocklist_mod.build(Path(tmp, 'out'), lock, src)

    @staticmethod
    def query(name, rd=True):
        q = struct.pack('>HHHHHH', 0x1234, 0x0100 if rd else 0, 1, 0, 0, 0)
        for label in name.split('.'):
            q += bytes([len(label)]) + label.encode()
        return q + b'\0' + struct.pack('>HH', 1, 1)

    def test_the_dns_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            company = Path(tmp, 'company-names')
            company.write_text('desk.example.com\n')
            flt = dns_mod.Filter(tcpersonal.Blocklist({'casino.example'}), str(company))
            forwarded = []

            def forward(packet):
                forwarded.append(packet)
                return b'answer'
            for name in ('www.casino.example', 'desk.example.com', 'api.desk.example.com'):
                reply = flt.answer(self.query(name), forward)
                self.assertEqual(reply[:2], b'\x12\x34')
                self.assertEqual(struct.unpack('>H', reply[2:4])[0] & 0x000F, 3)     # no such name
                self.assertEqual(struct.unpack('>H', reply[2:4])[0] & 0x8000, 0x8000)
                self.assertEqual(reply[12:], self.query(name)[12:])                   # the question echoed
            self.assertEqual(flt.answer(self.query('news.example.net'), forward), b'answer')
            self.assertEqual(len(forwarded), 1)
            self.assertEqual(flt.refused, 3)
            self.assertIsNone(flt.answer(b'\x00' * 5, forward))                      # not a query


# ---------- the helper ----------

class LocalClient:
    def __init__(self, ctl, uid):
        self.ctl, self.uid = ctl, uid

    def call(self, verb, args=None, body=None, size=0):
        return self.ctl.dispatch(self.uid, {'verb': verb, 'args': args or {}}), None


class Down:
    def call(self, *a, **k):
        raise tcweb.CtlError('not-running', 'down', 503)


class Hang:
    def call(self, *a, **k):
        raise tcweb.Unanswered('not-running', 'the Browser did not answer', 503)


class Helper(CtlCase):
    def setUp(self):
        super().setUp()
        origin_file = Path(self.tmp.name) / 'desk-origin'
        origin_file.write_text(ORIGIN + '\n')
        helper_mod.ORIGIN_FILE = str(origin_file)
        token = Path(self.tmp.name) / 'token'
        token.write_text('secret-token-123\n')
        self.peer = helper_mod.own_uid()

        class Handler(helper_mod.Handler):
            pass
        Handler.ctl = Down()
        Handler.profile = LocalClient(self.ctl, 1000)
        Handler.token_path = str(token)
        Handler.peer_uid = staticmethod(lambda client, port: self.peer)
        self.handler = Handler
        self.server = helper_mod.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, origin=ORIGIN, token='secret-token-123', host=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        h = {}
        if origin:
            h['Origin'] = origin
        if token:
            h['X-Thinclient-Web-Token'] = token
        if host:
            h['Host'] = host
        data = json.dumps(body).encode() if body is not None else None
        if data:
            h['Content-Type'] = 'application/json'
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        out = r.status, r.read(), dict(r.getheaders())
        conn.close()
        return out

    def test_choose_from_the_start_page(self):
        status, _, headers = self.ask('GET', '/choose?profile=personal', origin=None, token=None)
        self.assertEqual((status, headers['Location']), (303, 'https://desk.example.com/?thinclient=1'))
        self.assertEqual(self.ctl.chosen, 'personal')
        self.assertEqual(self.ask('GET', '/choose?profile=root', origin=None, token=None)[0], 400)
        self.assertEqual(self.ask('GET', '/choose?profile=work', origin=None, token=None,
                                  host='evil.example.com')[0], 403)
        self.peer = 990
        self.assertEqual(self.ask('GET', '/choose?profile=work', origin=None, token=None)[0], 403)

    def test_work_after_waiting_for_the_offer(self):
        self.offer = {'personal': False, 'until': None, 'answered': False}
        self.ctl.kiosk_start()
        status, _, headers = self.ask('GET', '/choose?profile=work&late=1', origin=None, token=None)
        self.assertEqual((status, headers['Location']), (303, 'https://desk.example.com/?thinclient=1'))
        self.assertTrue(self.ctl.late)
        # thinclient-profile-ctl not running: the Desk still opens (never stuck on the way to Work)
        desk = Path(self.tmp.name) / 'desk-url'
        desk.write_text('https://desk.example.com/\n')
        helper_mod.DESK_URL_FILE = str(desk)
        self.handler.profile = Down()
        status, _, headers = self.ask('GET', '/choose?profile=work&late=1', origin=None, token=None)
        self.assertEqual((status, headers['Location']), (303, 'https://desk.example.com/?thinclient=1'))
        self.assertEqual(self.ask('GET', '/choose?profile=work', origin=None, token=None)[0], 503)

    def test_the_session_calls(self):
        st = json.loads(self.ask('GET', '/session/status')[1])
        self.assertEqual(set(st), {'available', 'device', 'was', 'tz', 'chosen', 'offered', 'current',
                                   'next_id'})   # was: P394
        self.assertEqual(self.ask('GET', '/session/status', token=None)[0], 403)
        self.assertEqual(self.ask('GET', '/session/status', origin='https://other.example.net')[0], 403)
        status, body, _ = self.ask('POST', '/session/begin', {'session_id': st['next_id'], 'ticket': TICKET,
                                                              'profile': 'work', 'user': 'ana@example.com'})
        self.assertEqual((status, json.loads(body)), (200, {'session_id': st['next_id'], 'profile': 'work'}))
        self.assertEqual(json.loads(self.ask('POST', '/session/end', {'reason': 'sign-out'})[1]), {'ended': True})
        status, body, _ = self.ask('POST', '/session/begin', {'session_id': 'x', 'ticket': TICKET, 'profile': 'work'})
        self.assertEqual((status, json.loads(body)['error']), (400, 'bad-request'))

    def test_an_older_image_says_not_available(self):
        self.handler.profile = Down()
        self.assertEqual(json.loads(self.ask('GET', '/session/status')[1]), {'available': False})

    def test_a_profile_service_that_does_not_answer_in_time_is_asked_again(self):
        # second reading, 1 January 2027: no answer in time is not "nothing to record": 503, the Desk asks again
        self.handler.profile = Hang()
        self.assertEqual(self.ask('GET', '/session/status')[0], 503)
        self.handler.profile = Down()                      # not running: as before, nothing to record
        status, body, _ = self.ask('GET', '/session/status')
        self.assertEqual((status, json.loads(body)), (200, {'available': False}))

    def test_the_desks_status_call_counts_as_signed_in(self):
        # P251: only a signed-in person gets the Desk page, and it asks for the status at every load
        self.assertFalse(self.ctl.presence()['signed_in'])
        self.ask('GET', '/session/status')
        self.assertTrue(self.ctl.presence()['signed_in'])
        self.ask('POST', '/session/end', {'reason': 'sign-out'})      # its sign-out: the sign-in page follows
        self.assertFalse(self.ctl.presence()['signed_in'])


class Presence(CtlCase):
    """P251: what thinclient-power asks before it powers the PC off."""

    def test_idle_seconds_follow_the_seat(self):
        self.assertEqual(self.ctl.presence(), {'signed_in': False, 'idle_seconds': 0})
        self.ctl.seat(True, 30)
        self.clock.now += 100
        self.assertEqual(self.ctl.presence()['idle_seconds'], 130)
        self.ctl.seat(False)
        self.assertEqual(self.ctl.presence()['idle_seconds'], 0)

    def test_a_session_or_the_desk_counts_as_signed_in(self):
        self.ctl.begin(SID, TICKET, 'work', 'ana@example.com')
        self.assertTrue(self.ctl.presence()['signed_in'])
        self.ctl.end('sign-out')
        self.assertFalse(self.ctl.presence()['signed_in'])
        self.personal()
        self.assertTrue(self.ctl.presence()['signed_in'])
        self.ctl.kiosk_start()
        self.assertFalse(self.ctl.presence()['signed_in'])
        # the bar's own status calls (every two seconds) never count; the Desk's do, until the next kiosk start
        self.ctl.dispatch(1000, {'verb': 'status'})
        self.assertFalse(self.ctl.presence()['signed_in'])
        self.ctl.dispatch(1000, {'verb': 'status', 'args': {'desk': True}})
        self.assertTrue(self.ctl.dispatch(0, {'verb': 'presence'})['signed_in'])
        self.ctl.kiosk_start()
        self.assertFalse(self.ctl.presence()['signed_in'])

    def test_sessions_left_open_count_until_the_next_kiosk_start(self):
        # the service started again under a signed-in person: the PC never powers off under them
        self.ctl.begin(SID, TICKET, 'work', 'ana@example.com')
        source = Path(ctl_mod.__file__).read_text(encoding='utf-8')
        self.assertIn('ctl.desk_seen = bool(ctl.log_.open)\n    ctl.log_.left_open()', source)


# ---------- the bar, the windows and the files ----------

class End(unittest.TestCase):
    """Items 177-177c (owner, 28 December 2026): the red End over the browser's tab row, its own program."""

    def test_its_words(self):
        self.assertIsNone(end_mod.label(None))                       # no personal session: nothing shown
        self.assertEqual(end_mod.label({'warning': False, 'left': None}), 'End')
        self.assertEqual(end_mod.label({'warning': False, 'left': 900}), 'End')
        self.assertEqual(end_mod.label({'warning': True, 'left': 300}), 'End (5 min)')
        self.assertEqual(end_mod.label({'warning': True, 'left': 241}), 'End (5 min)')
        self.assertEqual(end_mod.label({'warning': True, 'left': 59}), 'End (1 min)')
        self.assertEqual(end_mod.label({'warning': True, 'left': 0}), 'End (1 min)')

    def test_its_size_over_the_three_window_buttons(self):
        self.assertEqual(end_mod.size(30, 1.0), (104, 40))
        self.assertEqual(end_mod.size(30, 1.25), (130, 50))
        self.assertEqual(end_mod.size(30, 1.5), (156, 60))
        self.assertEqual(end_mod.size(100, 1.0), (128, 40))          # longer words: wider, never cut
        self.assertEqual(end_mod.HEIGHT, tcwindow.END_HEIGHT)         # Guest's dialogs stand below it
        self.assertEqual(end_mod.scale_of({'scale': 1.25}), 1.25)
        for odd in (None, {}, {'scale': 'x'}, {'scale': True}, {'scale': 9}):
            self.assertEqual(end_mod.scale_of(odd), 1.0)

    def test_where_and_how_it_lives(self):
        self.assertEqual(end_mod.TOP_LAYER, 2)          # under a full-screen window: the lock screen lies above it
        self.assertEqual(end_mod.TOP_RIGHT, 1 | 8)
        source = (LIB / 'tcpersonal-end').read_text(encoding='utf-8')
        self.assertIn("struct.pack('=I', 0)))                   # keyboard: never", source)
        self.assertIn("text = None if screen_locked() else label(state)", source)
        self.assertIn("elif what == 'press' and", source)           # on the press, not the release
        self.assertIn("'personal-end'", source)

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX') and os.name == 'posix', 'needs Unix sockets')
    def test_it_asks_thinclient_profile_ctl_and_never_waits_long(self):
        path = os.path.join(TMP.name, 'end-ctl.sock')
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(path)
        server.listen(4)
        heard = []

        def answer():
            for reply in ({'ok': True, 'personal': {'warning': False}}, None):
                conn, _ = server.accept()
                with conn, conn.makefile('rb') as stream:
                    heard.append(tcweb.read_header(stream)['verb'])
                    if reply is not None:
                        tcweb.send_header(conn, reply)
                    else:
                        time.sleep(0.6)            # never answers in time
        thread = threading.Thread(target=answer, daemon=True)
        thread.start()
        try:
            self.assertEqual(end_mod.call('status', path), {'ok': True, 'personal': {'warning': False}})
            started = time.monotonic()
            self.assertIsNone(end_mod.call('status', path, timeout=0.2))           # never answers: no answer
            self.assertLess(time.monotonic() - started, 0.5)
            thread.join(2)
            self.assertEqual(heard, ['status', 'status'])
            self.assertIsNone(end_mod.call('status', os.path.join(TMP.name, 'none.sock')))
        finally:
            server.close()

    def test_no_answer_is_not_no_session(self):
        # Review of a6c7cf359 (MUST 1): a status that does not come keeps End as it was, its countdown going on.
        clock = Clock()
        heard = end_mod.Heard(clock)
        self.assertIsNone(end_mod.label(heard.now()))
        heard.answer({'ok': True, 'personal': {'warning': False, 'left': None}})
        heard.answer(None)
        self.assertEqual(end_mod.label(heard.now()), 'End')
        heard.answer({'ok': True, 'personal': {'warning': True, 'left': 300}})
        clock.now += 130
        heard.answer(None)                                   # thinclient-profile-ctl busy: End stays, counting on
        self.assertEqual(end_mod.label(heard.now()), 'End (3 min)')
        clock.now += 1000
        self.assertEqual(heard.now()['left'], 0)
        heard.answer({'ok': True, 'personal': {'warning': False, 'left': 400, 'warn': 300}})
        clock.now += 101
        heard.answer(None)                                   # no answer before the warning: End counts down anyway
        self.assertEqual(end_mod.label(heard.now()), 'End (5 min)')
        heard.answer({'ok': True, 'personal': None})         # the answer "no session": End goes
        self.assertIsNone(end_mod.label(heard.now()))
        source = (LIB / 'tcpersonal-end').read_text(encoding='utf-8')
        self.assertIn("threading.Thread(target=asker", source)                       # beside the drawing
        self.assertIn("threading.Thread(target=call, args=('personal-end',)", source)

    def test_the_words_are_drawn(self):
        try:
            font = end_mod.tcmark.Font.load()
        except end_mod.tcmark.FontError:
            self.skipTest('no DejaVu font here')
        w, h = end_mod.size(end_mod.text_width(font, 'End (5 min)', 1.0), 1.0)
        rows = end_mod.picture(font, 'End (5 min)', w, h, 1.0)
        self.assertEqual((len(rows), len(rows[0])), (h, 4 * w))
        self.assertEqual(rows[0][:4], bytes((0x28, 0x28, 0xc6, 255)))       # red at the corner
        self.assertIn(bytes((255, 255, 255, 255)), b''.join(rows))           # white letters


class Windows(unittest.TestCase):
    def test_personal_windows_go_to_their_workspace_and_are_never_closed(self):
        sent = []

        windows = [{'id': 7, 'pid': 1}]

        class Ipc:
            def request(self, kind, payload=''):
                if kind == tcwindow.GET_TREE:
                    return {'type': 'root', 'nodes': [{'type': 'workspace', 'name': 'personal', 'nodes': windows}]}
                if kind == tcwindow.GET_WORKSPACES:
                    return [{'name': 'desk', 'output': 'V-1', 'rect': {'width': 1280, 'height': 800}}]
                if kind == tcwindow.GET_OUTPUTS:
                    return [{'name': 'V-1', 'scale': 1.0}]
                sent.append(payload)
                return [{'success': True}] if kind == tcwindow.RUN_COMMAND else []

            def close(self):
                pass
        sway = tcwindow.Sway(connect=Ipc, proc='/nonexistent')
        sway.personal_uid = 1201
        orig = tcwindow.owner_uid
        tcwindow.owner_uid = lambda pid, proc='/proc': {1: 1201, 2: 4444}.get(pid)
        try:
            cmd = sway.place({'id': 7, 'pid': 1}, 1100, 1000)
            self.assertIn('move container to workspace personal', cmd)
            # items 177-177c: one window fills its workspace with no title row of sway's (no tabbed layout)
            self.assertNotIn('layout tabbed', cmd)
            self.assertIn('[con_id=7] floating disable', cmd)
            # a further window our extension could not make a tab (a page's popup): over the first, the whole screen
            windows.append({'id': 9, 'pid': 1})
            cmd = sway.place({'id': 9, 'pid': 1}, 1100, 1000)
            self.assertIn('[con_id=9] floating enable; [con_id=9] resize set width 1280 px height 800 px; '
                          '[con_id=9] move position 0 0; [con_id=9] focus', cmd)
            self.assertNotIn('kill', cmd)
            self.assertEqual(sway.place({'id': 8, 'pid': 2}, 1100, 1000), '[con_id=8] kill')   # a stranger's
            self.assertEqual(sway.refuse_fullscreen({'id': 7, 'pid': 1, 'fullscreen_mode': 1}, 1100, 1000),
                             '[con_id=7] fullscreen disable')
        finally:
            tcwindow.owner_uid = orig
        sway.show_personal()
        sway.end_personal()
        self.assertIn('workspace personal', sent)
        self.assertIn('workspace desk', sent)
        self.assertFalse([c for c in sent if 'bar personal' in c])      # items 177-177c: no bar any more
        with self.assertRaises(tcwindow.NotAvailable):
            tcwindow.Cage().show_personal()


class Definitions(unittest.TestCase):
    def read(self, rel):
        return (RFS / rel).read_text(encoding='utf-8')

    def test_the_sandbox(self):
        unit = self.read('etc/systemd/system/thinclient-personal.service')
        for line in ('User=tcpersonal', 'ProtectHome=tmpfs', 'ProtectSystem=strict', 'NoNewPrivileges=yes',
                     'BindPaths=/run/thinclient-personal/session/home:/home/tcpersonal',
                     'BindReadOnlyPaths=/run/thinclient-personal/session/policy:/etc/chromium/policies/managed',
                     'DeviceAllow=char-drm rw', 'KillMode=control-group',
                     'StandardOutput=null', 'StandardError=null'):     # nothing of the browser's in the journal
            self.assertIn(line, unit.splitlines())
        for hidden in ('/run/thinclient ', '/run/thinclient-web', '/etc/thinclient ', '/run/thinclient-data',
                       '/run/thinclient-vault', '/etc/chromium/native-messaging-hosts', 'io.systemd.Resolve'):
            self.assertIn(hidden, unit.replace('\n', ' ') + ' ')
        self.assertNotIn('[Install]', unit)                                 # started by the root service only
        self.assertIn('Requires=thinclient-personal-dns.service', unit.splitlines())
        self.assertNotIn('Requires=thinclient-profile-ctl', unit)           # its stop must not end Personal first
        web = self.read('etc/systemd/system/thinclient-web.service')
        self.assertIn('-/run/thinclient-personal', web)                     # the Web browser never sees it
        dns = self.read('etc/systemd/system/thinclient-personal-dns.service')
        self.assertIn('DynamicUser=yes', dns)
        self.assertNotIn('[Install]', dns)

    def test_the_kiosk_and_the_build(self):
        kiosk = self.read('etc/systemd/system/thinclient-kiosk.service')
        self.assertIn('ExecStartPre=-+/usr/local/sbin/thinclient-profile-ctl kiosk-start', kiosk)
        ctl = self.read('etc/systemd/system/thinclient-profile-ctl.service')
        self.assertIn('ExecStop=/usr/local/sbin/thinclient-profile-ctl stop', ctl)
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('--home-dir /home/tcpersonal --shell /usr/sbin/nologin', customize)
        self.assertIn('systemctl enable thinclient-profile-ctl.service', customize)
        self.assertNotIn('enable thinclient-personal.service', customize)
        build = (MODULE / 'build.sh').read_text(encoding='utf-8')
        self.assertIn('blocklist.py" build --dest "$work/render/rootfs/usr/share/thinclient/personal/blocklist"',
                      build)
        launcher = self.read('usr/local/bin/thinclient-personal-browser')
        self.assertNotIn('--app', launcher)
        self.assertIn('--user-data-dir="$HOME/.profile"', launcher)


if __name__ == '__main__':
    unittest.main()
