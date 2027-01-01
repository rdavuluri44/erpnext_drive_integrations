"""The session lock (owner, 21 December 2026: "we didn't build a session lock. we need it and unlocking by the passkey
again"; screens agreed 22 December 2026, Table 6; Decision 2: the phone-app unlock built switched off).

"now" (Lock in the menu; Win+L until 25 December 2026) and the idle lock only while someone is signed in; the agreed
texts; only the signed-in person's passkey unlocks (the sign-in service's own answer, asked by the service, never the
page); never an unlock by a failure (the lock window
ending, missing, or the service starting under a lock all end the session); the session's end after web.idle_minutes;
other services' sway commands kept from the lock; the settings with their defaults and ranges; the sway binding. The
service and its library are imported for real from the image's files; sway, Chromium and the sign-in service are
faked. Written with AI assistance (Claude).
"""
import importlib.machinery
import importlib.util
import ast
import json
import os
import re
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / 'integrations' / 'thinclient'
RFS = MODULE / 'rootfs'
LIB = RFS / 'usr/local/lib/thinclient'
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import thinclient as tc  # noqa: E402
import tclock  # noqa: E402
import tcmark  # noqa: E402
import tcsettings  # noqa: E402
import tcwindow  # noqa: E402

CONFIG = RFS / 'usr/share/thinclient/sway/config'
PAGE = RFS / 'usr/share/thinclient/pages/lock.html'
SIGNIN = 'https://sso.example.org/if/flow/cloud-passkey-login/?next=%2Fapi%2Fv3%2Fcore%2Fusers%2Fme%2F'


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


lockd = load('thinclient_lock', RFS / 'usr/local/sbin/thinclient-lock')
consent = load('thinclient_consent_host', RFS / 'usr/local/sbin/thinclient-consent-host')
picture = load('tclock_wait', LIB / 'tclock-wait')
PAGES = RFS / 'usr/share/thinclient/pages'


class TextsTest(unittest.TestCase):
    def test_the_agreed_texts_of_table_6(self):
        self.assertEqual(tclock.TEXTS['locked'].format(name='Asha'), 'Locked. Asha is signed in.')
        self.assertEqual(tclock.TEXTS['other'].format(name='Asha'),
                         'Only Asha can unlock this screen. To use this PC now, restart it.')
        self.assertEqual(tclock.TEXTS['failed'], 'Unlock did not work. The screen is still locked.')
        self.assertEqual(tclock.TEXTS['button'], 'Unlock')

    def test_the_agreed_texts_without_a_name(self):
        # owner, 22 December 2026: "yes, agree all four texts"
        self.assertEqual(tclock.TEXTS['locked_no_name'], 'Locked.')
        self.assertEqual(tclock.TEXTS['other_no_name'],
                         'Only the person who is signed in can unlock this screen. To use this PC now, restart it.')
        text = urllib.parse.unquote(tclock.page_url('other', '', '').split('#')[1].split('&')[0][2:])
        self.assertEqual(text, tclock.TEXTS['other_no_name'])

    def test_the_phone_unlock_is_off_by_default_and_the_two_digits_are_gone(self):
        # P422 (1 January 2027): the two-character code replaces Decision 2's two digits; its one switch is
        # phone_signin.unlock, off; the old lock.phone_unlock is retired (accepted, never used)
        self.assertFalse(hasattr(tclock, 'TEXT_PENDING_OWNER'))
        self.assertFalse(hasattr(tclock, 'phone_digits'))
        self.assertIs(tcsettings.DEFAULTS['phone_signin']['unlock'], False)
        self.assertNotIn('phone_unlock', tcsettings.DEFAULTS['lock'])
        self.assertNotIn('phone_unlock', tclock.settings('/nonexistent'))
        url = tclock.page_url('locked', 'Asha', SIGNIN)
        for key in ('p=', 'i=', 'c=', 'y=', 'w=', 'k='):
            self.assertNotIn('&' + key, url)
        self.assertIn('Initiate%20login%20on%20your%20phone', tclock.page_url('locked', 'Asha', SIGNIN, {}))

    def test_the_page_carries_its_text_and_where_unlock_goes(self):
        url = tclock.page_url('locked', 'Asha', SIGNIN)
        self.assertTrue(url.startswith(tclock.PAGE + '#'))
        from urllib.parse import parse_qs
        q = parse_qs(url.split('#', 1)[1])
        self.assertEqual(q['t'], ['Locked. Asha is signed in.'])
        self.assertEqual(q['b'], ['Unlock'])
        self.assertEqual(q['u'], [SIGNIN])
        self.assertEqual(q['f'], ['Unlock did not work. The screen is still locked.'])
        self.assertNotIn('u', parse_qs(tclock.page_url('failed', 'Asha', '').split('#', 1)[1]))

    def test_the_page_shows_only_what_it_is_given(self):
        html = PAGE.read_text(encoding='utf-8')
        self.assertIn('logo.js', html)
        self.assertIn('textContent', html)
        self.assertNotIn('innerHTML', html)

    def test_the_page_takes_only_enter_to_its_button(self):
        html = PAGE.read_text(encoding='utf-8')
        script = html.split('<script>', 1)[1]
        # every key is dropped but Enter or Space on the button; Enter elsewhere presses the button; a held key once
        self.assertIn("if (e.repeat) { e.preventDefault(); return; }", script)
        self.assertIn("if (e.target === b && (e.key === 'Enter' || e.key === ' ')) return;", script)
        self.assertIn("if (e.key === 'Enter' && !b.hidden) { b.focus(); b.click(); }", script)
        self.assertLess(script.index('e.repeat'), script.index('b.click()'))
        self.assertTrue((RFS / 'usr/share/thinclient/pages/lock.html').is_file())

    def test_first_name(self):
        self.assertEqual(tclock.first_name('Asha Rao', 'asha@example.org'), 'Asha')
        self.assertEqual(tclock.first_name('', 'ravi.kumar@example.org'), 'Ravi')
        self.assertEqual(tclock.first_name('', ''), '')
        self.assertEqual(tclock.first_name('<b>x', ''), 'bx')
        self.assertEqual(tclock.page_url('locked', '', '').split('#')[1].split('&')[0], 't=Locked.')


class SamePersonTest(unittest.TestCase):
    def me(self, email, active=True, pk=7, original=None):
        return {'user': {'pk': pk, 'username': 'x', 'name': 'X', 'email': email, 'is_active': active},
                'original': original}

    def test_only_the_same_email_unlocks(self):
        self.assertTrue(tclock.same_person('asha@example.org', self.me('asha@example.org')))
        self.assertTrue(tclock.same_person('Asha@Example.org ', self.me('asha@example.org')))
        self.assertFalse(tclock.same_person('asha@example.org', self.me('ravi@example.org')))
        self.assertFalse(tclock.same_person('asha@example.org', self.me('asha@example.org', active=False)))

    def test_fails_closed(self):
        for me in (None, {}, {'user': None}, {'user': {}}, {'user': {'email': ''}}, {'user': {'email': 5}}, []):
            self.assertFalse(tclock.same_person('asha@example.org', me))
        for user in ('', 'Administrator', None, 'Guest'):
            self.assertFalse(tclock.same_person(user, self.me('asha@example.org')))
        for pk in (None, '7', True):        # no account number: not the same person
            self.assertFalse(tclock.same_person('asha@example.org', self.me('asha@example.org', pk=pk)))

    def test_the_same_account_once_it_is_known(self):
        # review, 22 December 2026: the account's number is noted at the session's first unlock and must match later
        self.assertTrue(tclock.same_person('asha@example.org', self.me('asha@example.org', pk=7), 7))
        self.assertFalse(tclock.same_person('asha@example.org', self.me('asha@example.org', pk=8), 7))
        self.assertEqual(tclock.account(self.me('asha@example.org', pk=7)), 7)
        self.assertIsNone(tclock.account({'user': {'pk': False}}))

    def test_never_while_an_administrator_acts_as_someone_else(self):
        me = self.me('asha@example.org', original={'pk': 1, 'username': 'admin', 'email': 'admin@example.org'})
        self.assertFalse(tclock.same_person('asha@example.org', me))


class FakeOpener:
    """Answers the Desk's redirects: each URL -> (status, Location)."""

    def __init__(self, chain):
        self.chain, self.asked = chain, []

    def open(self, request, timeout=None):
        url = request.full_url
        self.asked.append(url)
        self.assert_no_cookie(request)
        status, location = self.chain.get(url, (200, None))
        if status == 200:
            return _Ok()
        raise urllib.error.HTTPError(url, status, 'redirect', {'Location': location} if location else {}, None)

    @staticmethod
    def assert_no_cookie(request):
        assert not request.get_header('Cookie')


class _Ok:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class SigninTest(unittest.TestCase):
    def test_the_flow_the_desk_uses_is_found_without_loading_the_desk(self):
        opener = FakeOpener({
            'https://erp.example.org/place_holder':
                (302, 'https://erp.example.org/outpost.goauthentik.io/start?rd=x'),
            'https://erp.example.org/outpost.goauthentik.io/start?rd=x':
                (302, 'https://sso.example.org/application/o/authorize/?client_id=a'),
            'https://sso.example.org/application/o/authorize/?client_id=a':
                (302, '/if/flow/cloud-passkey-login/?next=%2Fapplication%2Fo%2Fauthorize%2F'),
        })
        self.assertEqual(tclock.signin_url('https://erp.example.org/place_holder', opener), SIGNIN)
        self.assertEqual(len(opener.asked), 3)

    def test_the_default_flow_when_none_is_named(self):
        opener = FakeOpener({'https://erp.example.org/': (302, 'https://sso.example.org/application/o/authorize/')})
        self.assertEqual(tclock.signin_url('https://erp.example.org/', opener),
                         'https://sso.example.org/flows/-/default/authentication/?next=%2Fapi%2Fv3%2Fcore%2Fusers%2Fme%2F')

    def test_nothing_found(self):
        self.assertEqual(tclock.signin_url('https://erp.example.org/', FakeOpener({})), '')
        self.assertEqual(tclock.signin_url('http://erp.example.org/', FakeOpener({})), '')
        self.assertEqual(tclock.signin_url('', FakeOpener({})), '')
        opener = FakeOpener({'https://erp.example.org/': (302, 'http://sso.example.org/')})
        self.assertEqual(tclock.signin_url('https://erp.example.org/', opener), '')

    def test_at_me_and_cookies(self):
        origin = 'https://sso.example.org'
        self.assertTrue(tclock.at_me('https://sso.example.org/api/v3/core/users/me/', origin))
        self.assertFalse(tclock.at_me('https://evil.example.net/api/v3/core/users/me/', origin))
        self.assertFalse(tclock.at_me('https://sso.example.org/if/flow/x/', origin))
        cookies = [{'name': 'authentik_session', 'value': 'abc', 'domain': 'sso.example.org'},
                   {'name': 'other', 'value': 'zzz', 'domain': '.example.net'},
                   {'name': 'bad;name', 'value': 'v', 'domain': 'sso.example.org'},
                   {'name': 'csrf', 'value': 'a;b', 'domain': 'sso.example.org'},
                   {'name': 'parent', 'value': 'p', 'domain': '.example.org'}]
        self.assertEqual(tclock.cookie_header(cookies, origin), 'authentik_session=abc; parent=p')

    def test_whoami_asks_the_service_with_the_cookie(self):
        seen = {}

        def opener(request, timeout=None):
            seen['url'], seen['cookie'] = request.full_url, request.get_header('Cookie')

            class Answer(_Ok):
                def read(self, n):
                    return json.dumps({'user': {'email': 'asha@example.org'}}).encode()
            return Answer()
        me = tclock.whoami('https://sso.example.org', 'authentik_session=abc', opener)
        self.assertEqual(me['user']['email'], 'asha@example.org')
        self.assertEqual(seen, {'url': 'https://sso.example.org/api/v3/core/users/me/',
                                'cookie': 'authentik_session=abc'})
        self.assertIsNone(tclock.whoami('https://sso.example.org', '', opener))


class DueTest(unittest.TestCase):
    S = dict(tclock.DEFAULTS)

    def test_lock_after_15_minutes_end_after_an_hour(self):
        self.assertIsNone(tclock.due(False, True, 'a@b.c', 14 * 60, self.S))
        self.assertEqual(tclock.due(False, True, 'a@b.c', 15 * 60, self.S), 'lock')
        self.assertIsNone(tclock.due(True, True, 'a@b.c', 59 * 60, self.S))
        self.assertEqual(tclock.due(True, True, 'a@b.c', 60 * 60 + 60, self.S), 'end')

    def test_nobody_signed_in_nothing(self):
        self.assertIsNone(tclock.due(False, False, '', 10 * 3600, self.S))
        self.assertIsNone(tclock.due(False, True, '', 15 * 60, self.S))     # no user known: no lock


class WhileLockedTest(unittest.TestCase):
    def test_nothing_is_brought_forward(self):
        self.assertEqual(tclock.while_locked('[con_id=5] move container to workspace desk; [con_id=5] focus'),
                         '[con_id=5] move container to workspace desk')
        self.assertEqual(tclock.while_locked('[con_id=5] fullscreen enable'), '')
        self.assertEqual(tclock.while_locked('workspace desk; bar desk mode overlay'), '')     # no bar shown either
        self.assertEqual(tclock.while_locked('[con_id=7] move scratchpad'), '[con_id=7] move scratchpad')
        self.assertEqual(tclock.while_locked('mode default'), '')
        self.assertEqual(tclock.while_locked('workspace personal; bar power mode dock'), '')
        self.assertEqual(tclock.while_locked('bar desk mode invisible; workspace desk'), 'bar desk mode invisible')
        self.assertEqual(tclock.while_locked('[con_id=5] fullscreen disable'), '[con_id=5] fullscreen disable')

    def test_tcwindow_keeps_to_it(self):
        sent = []

        class Ipc:
            def request(self, kind, payload=''):
                sent.append(payload)
                return [{'success': True}]

            def close(self):
                pass
        with tempfile.TemporaryDirectory() as tmp:
            sway = tcwindow.Sway(connect=lambda: Ipc(), proc=tmp)
            sway.lock_state = os.path.join(tmp, 'locked')
            sway.command('[con_id=5] focus')
            self.assertEqual(sent, ['[con_id=5] focus'])
            tclock.write_state(4242, sway.lock_state)
            self.assertEqual(sway.command('[con_id=5] focus'), [])
            sway.command('[con_id=5] move container to workspace desk; [con_id=5] fullscreen enable')
            self.assertEqual(sent[-1], '[con_id=5] move container to workspace desk')
            self.assertIsNone(sway.place({'id': 9, 'pid': 4242}, 1, 2))     # the lock window: left alone
            self.assertIsNone(sway.refuse_fullscreen({'id': 9, 'pid': 4242, 'fullscreen_mode': 0}, 1, 2))
            self.assertEqual(len(sent), 2)
            tclock.clear_state(sway.lock_state)
            self.assertIsNone(sway.locked())

    def test_a_broken_state_file_still_means_locked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'locked')
            self.assertIsNone(tclock.locked_pid(path))
            Path(path).write_text('{', encoding='utf-8')
            self.assertEqual(tclock.locked_pid(path), 0)


class CdpTest(unittest.TestCase):
    @unittest.skipUnless(hasattr(os, 'pipe') and os.name == 'posix', 'pipes and select on files: Linux')
    def test_messages_over_the_pipe(self):
        to_chrome_r, to_chrome_w = os.pipe()
        from_chrome_r, from_chrome_w = os.pipe()
        cdp = tclock.Cdp(to_chrome_w, from_chrome_r)
        n = cdp.send('Target.setDiscoverTargets', {'discover': True})
        self.assertEqual(json.loads(os.read(to_chrome_r, 4096).rstrip(b'\0')),
                         {'id': n, 'method': 'Target.setDiscoverTargets', 'params': {'discover': True}})
        os.write(from_chrome_w, b'{"method":"Target.targetCreated","params":{}}\0{"id":2,"res')
        self.assertEqual(cdp.poll(1), [{'method': 'Target.targetCreated', 'params': {}}])
        os.write(from_chrome_w, b'ult":{"ok":true}}\0')
        self.assertEqual(cdp.poll(1), [{'id': 2, 'result': {'ok': True}}])
        os.close(from_chrome_w)
        cdp.poll(1)
        self.assertTrue(cdp.closed)
        cdp.close()
        os.close(to_chrome_r)


# ---------- the service ----------

class FakeProc:
    def __init__(self, pid=4242):
        self.pid, self.code = pid, None

    def poll(self):
        return self.code


class FakeCdp:
    def __init__(self):
        self.sent, self.inbox, self.closed, self.cookies = [], [], False, []
        self.next_target = 100

    def send(self, method, params=None):
        self.sent.append((method, params or {}))
        return len(self.sent)

    def poll(self, seconds=0):
        out, self.inbox = self.inbox, []
        return out

    def call(self, method, params=None, seconds=5):
        self.send(method, params)
        if method == 'Target.createTarget':
            self.next_target += 1
            return {'targetId': f'T{self.next_target}'}, []
        if method == 'Storage.getCookies':
            return {'cookies': self.cookies}, []
        return {}, []

    def page(self, tid, url, created=False):
        self.inbox.append({'method': 'Target.targetCreated' if created else 'Target.targetInfoChanged',
                           'params': {'targetInfo': {'targetId': tid, 'type': 'page', 'url': url}}})

    def close(self):
        self.closed = True


class SwayModel:
    """sway's workspace rules, as a model (sway 1.10's sources): "workspace X" shows X on its monitor and focuses that
    monitor, or makes X on the focused one; a workspace left empty and not shown goes. A monitor taken away moves its
    workspaces to another one (an empty one shown there goes); given back, the workspaces made on it come back to it
    and it shows one of them."""
    KEEP = ('desk', 'personal')     # workspaces with windows

    def __init__(self, shown, focus, hidden=()):
        self.order, self.shown = list(shown), dict(shown)
        self.where = {ws: mon for mon, ws in shown.items()}
        self.where.update(dict(hidden))
        self.home = dict(self.where)
        self.focus, self.gone, self.off, self.bars, self.stuck = focus, set(), set(), [], set()

    def outputs_and_workspaces(self):
        return self.outputs(), self.workspaces()

    def outputs(self):
        return [{'name': m, 'active': m not in self.gone, 'focused': m == self.focus, 'power': m not in self.off,
                 'current_workspace': None if m in self.gone else self.shown.get(m)} for m in self.order]

    def workspaces(self):
        return [{'name': ws, 'output': mon} for ws, mon in self.where.items()]

    def switch(self, name):
        mon = self.where.get(name, self.focus)
        if mon in self.stuck:
            return False
        left = self.shown.get(mon)
        if left and left != name and left not in self.KEEP:
            self.where.pop(left, None)
        self.shown[mon], self.where[name], self.focus = name, mon, mon
        self.home.setdefault(name, mon)
        return True

    def run(self, command):
        ok = True
        for part in command.split('; '):
            words = part.replace('"', '').split(' ')
            if words[:2] == ['focus', 'output']:
                self.focus = words[2]
            elif words[0] == 'workspace':
                ok = self.switch(words[1]) and ok
            elif words[0] == 'output' and words[2:] == ['power', 'off']:
                self.off.add(words[1])
            elif words[0] == 'output' and words[2:] == ['power', 'on']:
                self.off.discard(words[1])
            elif words[0] == 'bar':
                self.bars.append(part.strip())      # any bar command (there is no Personal bar any more)
        return ok

    def unplug(self, mon):
        other = [m for m in self.order if m != mon and m not in self.gone][0]
        shown = self.shown.pop(mon, None)
        for ws, m in list(self.where.items()):
            if m == mon:
                if ws == shown and ws not in self.KEEP and ws != 'thinclient-lock':
                    del self.where[ws]
                else:
                    self.where[ws] = other
        self.gone.add(mon)
        self.focus = other if self.focus == mon else self.focus

    def plug(self, mon):
        self.gone.discard(mon)
        back = [ws for ws, m in self.where.items() if self.home.get(ws) == mon]
        for ws in back:
            self.where[ws] = mon
        self.shown[mon] = sorted(back, key=lambda ws: ws not in self.KEEP)[0] if back else '9'
        self.where.setdefault(self.shown[mon], mon)


class FakeSystem:
    def __init__(self):
        self.signed_in, self.idle, self.cur = True, 0, {'user': 'asha@example.org', 'profile': 'work'}
        self.sway_cmds, self.ended, self.stopped, self.me = [], [], 0, None
        self.proc, self.cdp, self.views_ = FakeProc(), FakeCdp(), []
        self.started_urls = []

    def presence(self):
        return {'signed_in': self.signed_in, 'idle_seconds': self.idle}

    def current(self):
        if self.cur == 'no answer':
            raise lockd.CtlError('failed', 'thinclient-profile-ctl did not answer', 502)
        return self.cur

    def phone(self, verb, args=None, seconds=None):
        # P422: thinclient-profile-ctl's phone side; no answer here, so the way is off: exactly today's lock page
        # (test_thinclient_phone_signin_lock has the helper)
        return {}

    on_end = None                   # a test's look at the moment the session ends (before the kiosk restarts)

    def end_session(self, reason, before_restart=None, stuck_seconds=None):
        self.ended.append(reason)
        self.stuck_seconds = stuck_seconds
        self.cur, self.signed_in = None, False
        if self.on_end:
            self.on_end()
        if before_restart:
            before_restart()
        return True

    model = None                    # a SwayModel when a test needs sway's monitors

    def sway(self, command):
        self.sway_cmds.append(command)
        return self.model.run(command) if self.model else True

    def views(self):
        return self.views_

    def outputs(self):
        return self.model.outputs() if self.model else []

    def workspaces(self):
        return self.model.workspaces() if self.model else []

    def desk_url(self):
        return 'https://erp.example.org/place_holder'

    def signin_url(self, desk):
        return SIGNIN

    def whoami(self, origin, cookie):
        self.asked = (origin, cookie)
        return self.me

    def start_browser(self, url):
        self.started_urls.append(url)
        return self.proc, self.cdp

    def stop_browser(self, proc, cdp):
        self.stopped += 1

    reports, restarts = 0, 0        # the stuck kiosk's fault report and the PC's restart (order in `order`)
    order = ()

    def report_stuck(self):
        self.reports += 1
        self.order = tuple(self.order) + ('report',)
        return True

    def restart_pc(self):
        self.restarts += 1
        self.order = tuple(self.order) + ('restart',)

    late = False                    # what the last look just before the restart finds: the kiosk ended after all

    def late_end(self, before_restart=None):
        self.order = tuple(self.order) + ('look',)
        if self.late and before_restart:
            before_restart()
        return self.late

    pictures_on = pictures_off = 0  # the still picture while the lock page starts (tclock-wait)
    picture_fails = False
    picture_after = None            # how many sway commands had gone when it started

    def start_picture(self):
        if self.picture_fails:
            raise OSError('sway\'s Wayland socket is not there')
        self.pictures_on += 1
        self.picture_after = len(self.sway_cmds)
        return ('picture', self.pictures_on)

    def stop_picture(self, proc):
        self.pictures_off += 1

    end_gone = True                 # what end_away answers
    ends_away = 0

    def end_away(self, seconds=None):
        self.ends_away += 1
        return self.end_gone


class EndAwayTest(unittest.TestCase):
    """Review of the join (31 December 2026): the lock ends Personal's red End itself."""

    def fake_proc(self, root, pid, argv, state='S'):
        d = os.path.join(root, str(pid))
        os.makedirs(d)
        with open(os.path.join(d, 'cmdline'), 'wb') as f:
            f.write(b'\0'.join(a.encode() for a in argv) + b'\0')
        with open(os.path.join(d, 'stat'), 'wb') as f:
            f.write(f'{pid} (python3) {state} 1 1'.encode())
        return d

    def test_only_ends_own_program_never_the_loop_that_starts_it(self):
        with tempfile.TemporaryDirectory() as root:
            me = os.geteuid()
            self.fake_proc(root, 101, ['/usr/bin/python3', lockd.END_PROGRAM])
            self.fake_proc(root, 102, [lockd.END_PROGRAM])
            self.fake_proc(root, 103, ['sh', '-c', f'while :; do {lockd.END_PROGRAM}; sleep 2; done'])
            self.fake_proc(root, 104, ['/usr/bin/python3', lockd.END_PROGRAM], state='Z')
            self.fake_proc(root, 105, ['/usr/bin/python3', '/usr/local/lib/thinclient/tcpower-bar'])
            os.makedirs(os.path.join(root, 'self'))
            system = lockd.System.__new__(lockd.System)
            system.kiosk = mock.Mock(pw_uid=me)
            self.assertEqual(sorted(system.end_programs(root)), [101, 102])
            system.kiosk = mock.Mock(pw_uid=me + 1)          # another user's: never
            self.assertEqual(system.end_programs(root), [])

    def test_killed_until_gone_and_false_when_one_stays(self):
        system = lockd.System.__new__(lockd.System)
        left = [[7, 8], [8], []]
        system.end_programs = lambda: left.pop(0) if len(left) > 1 else left[0]
        with mock.patch.object(lockd.os, 'kill') as kill, mock.patch.object(lockd.time, 'sleep'):
            self.assertTrue(system.end_away())
        self.assertEqual(kill.call_args_list, [mock.call(7, lockd.signal.SIGKILL), mock.call(8, lockd.signal.SIGKILL),
                                               mock.call(8, lockd.signal.SIGKILL)])
        system.end_programs = lambda: [9]                   # it does not go (e.g. not ours to kill)
        clock = iter([0.0, 0.5, 2.0])
        with mock.patch.object(lockd.os, 'kill', side_effect=PermissionError), \
                mock.patch.object(lockd.time, 'sleep'), mock.patch.object(lockd.time, 'monotonic', lambda: next(clock)):
            self.assertFalse(system.end_away())


class LockerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, 'locked')
        self.now = [1000.0]
        self.system = FakeSystem()
        self.locker = lockd.Locker(self.system, clock=lambda: self.now[0], settings=lambda: dict(tclock.DEFAULTS),
                                   state=self.state)
        locker = self.locker
        self.round_only = locker.tick

        def tick():                 # the cover's own thread runs beside the round, as in the service
            locker.cover_round()
            return lockd.Locker.tick(locker)
        locker.tick = tick

    def tearDown(self):
        self.tmp.cleanup()

    def locked_with_window(self):
        self.locker.set_name('asha@example.org', 'Asha Rao')
        self.assertEqual(self.locker.now(), {'locked': True})
        self.system.cdp.page('T1', self.system.started_urls[0], created=True)
        self.system.views_ = [{'id': 5, 'pid': 1, 'focused': False, 'fullscreen': False},
                              {'id': 9, 'pid': 4242, 'focused': False, 'fullscreen': False}]
        self.locker.tick()

    def test_nobody_signed_in_win_l_does_nothing(self):
        self.system.cur = None
        self.assertEqual(self.locker.now(), {'locked': False})
        self.assertEqual(self.system.sway_cmds, [])
        self.assertIsNone(tclock.locked_pid(self.state))

    def test_lock_from_the_desks_menu_says_when_it_cannot_tell(self):
        # P198 (25 December 2026): Lock in the person's menu is the same "now"; "not known" is not "nobody signed in".
        self.system.cur = 'no answer'
        self.assertEqual(self.locker.now(), {'locked': False, 'known': False})
        self.assertEqual(self.system.sway_cmds, [])
        self.system.cur = {'user': 'asha@example.org', 'profile': 'work'}
        self.assertEqual(self.locker.now(), {'locked': True})
        self.assertEqual(self.locker.now(), {'locked': True}, 'already locked')

    def test_the_log_says_who_asked_for_the_lock(self):
        # 29 December 2026: "now" is Lock in the person's menu (the kiosk user) or a call by root; Win+L locks nothing
        said = []
        with mock.patch.object(tclock, 'log', said.append):
            self.assertEqual(self.locker.now(), {'locked': True})
        self.assertTrue(said and said[-1].startswith("lock: locked (Lock in the person's menu)"), said)
        self.assertNotIn('win+l', ' '.join(said))
        self.system.cur = {'user': 'asha@example.org', 'profile': 'work'}
        other = lockd.Locker(self.system, clock=lambda: self.now[0], settings=lambda: dict(tclock.DEFAULTS),
                             state=self.state + '-2')
        with mock.patch.object(tclock, 'log', said.append):
            other.now('root')
        self.assertTrue(said[-1].startswith('lock: locked (asked by root on the thin client)'), said)

    def test_win_l_hides_the_desk_at_once_then_the_lock_window_comes_in_front(self):
        seen = []
        away = self.system.end_away
        self.system.end_away = lambda *a: seen.append((tclock.locked_pid(self.state), list(self.system.sway_cmds),
                                                       list(self.system.started_urls), a)) or away(*a)
        self.locked_with_window()
        # the lock command first; then Personal's End ended and checked gone, the state already written (sway's loop
        # does not start it again), before the lock window starts; and again in the round
        self.assertEqual(seen[0], (0, [lockd.LOCK_SWAY], [], ()))
        self.assertEqual(len(seen), 2)
        self.assertEqual(self.system.sway_cmds[0], lockd.LOCK_SWAY)
        self.assertIn('Locked.%20Asha%20is%20signed%20in.', self.system.started_urls[0])
        self.assertEqual(tclock.locked_pid(self.state), 4242)
        self.assertEqual(self.system.sway_cmds[-1], '[con_id=9] fullscreen enable; [con_id=9] focus')
        self.assertIn(('Target.setDiscoverTargets', {'discover': True}), self.system.cdp.sent)

    def test_the_same_persons_passkey_unlocks_back_where_they_were(self):
        self.locked_with_window()
        self.system.cdp.cookies = [{'name': 'authentik_session', 'value': 'abc', 'domain': 'sso.example.org'}]
        self.system.me = {'user': {'pk': 7, 'email': 'asha@example.org'}}
        self.system.cdp.page('T1', SIGNIN)
        self.locker.tick()
        self.assertTrue(self.locker.locked)
        self.system.cdp.page('T1', 'https://sso.example.org/api/v3/core/users/me/')
        self.locker.tick()
        self.assertFalse(self.locker.locked)
        self.assertEqual(self.system.asked, ('https://sso.example.org', 'authentik_session=abc'))
        self.assertIsNone(tclock.locked_pid(self.state))
        self.assertEqual(self.system.sway_cmds[-1], 'mode default; workspace desk')
        self.assertEqual(self.system.ended, [])
        self.assertIn(('Storage.clearCookies', {}), self.system.cdp.sent)

    def test_an_end_that_does_not_go_is_logged_and_ended_again_each_round(self):
        self.system.end_gone = False
        said = []
        with mock.patch.object(tclock, 'log', said.append):
            self.locked_with_window()
            self.locker.tick()
        self.assertTrue(self.locker.locked)                 # the lock stays; End is ended again each round
        self.assertEqual(self.system.ends_away, 3)          # after the lock command, and two rounds
        self.assertIn("lock: Personal's End is still there after it was ended; ended again each round", said)

    def test_the_end_is_ended_on_every_way_to_the_lock(self):
        # the idle end and a service that started while locked go through the same lock command
        tclock.write_state(0, self.state)
        self.locker.tick()
        self.assertEqual(self.system.ends_away, 1)          # after the lock command
        self.assertEqual(self.system.ended, ['unknown'])

    def test_no_end_is_touched_while_not_locked(self):
        self.system.idle = 0
        self.locker.tick()
        self.locker.tick()
        self.assertEqual(self.system.ends_away, 0)

    def test_personal_goes_back_to_its_workspace(self):
        self.system.cur = {'user': 'asha@example.org', 'profile': 'personal'}
        self.locked_with_window()
        self.system.me = {'user': {'pk': 7, 'email': 'asha@example.org'}}
        self.system.cdp.page('T1', 'https://sso.example.org/api/v3/core/users/me/')
        self.locker.tick()
        self.assertEqual(self.system.sway_cmds[-1], 'mode default; workspace desk; workspace personal')

    def test_another_persons_passkey_keeps_it_locked(self):
        self.locked_with_window()
        self.system.me = {'user': {'email': 'ravi@example.org'}}
        self.system.cdp.page('T1', 'https://sso.example.org/api/v3/core/users/me/')
        self.locker.tick()
        self.assertTrue(self.locker.locked)
        create = [p for m, p in self.system.cdp.sent if m == 'Target.createTarget'][-1]
        self.assertIn('Only%20Asha%20can%20unlock%20this%20screen.', create['url'])
        self.assertIn(('Target.closeTarget', {'targetId': 'T1'}), self.system.cdp.sent)
        self.assertIn(('Storage.clearCookies', {}), self.system.cdp.sent)
        self.assertEqual(tclock.locked_pid(self.state), 4242)

    def test_no_answer_or_too_long_is_a_failed_unlock(self):
        self.locked_with_window()
        self.system.cdp.page('T1', SIGNIN)
        self.locker.tick()
        self.now[0] += 121
        self.locker.tick()
        create = [p for m, p in self.system.cdp.sent if m == 'Target.createTarget'][-1]
        self.assertIn('Unlock%20did%20not%20work.', create['url'])
        self.assertTrue(self.locker.locked)
        self.system.me = None
        self.system.cdp.page('T101', 'https://sso.example.org/api/v3/core/users/me/')
        self.locker.tick()
        self.assertTrue(self.locker.locked)

    def test_another_page_or_site_never_stays(self):
        self.locked_with_window()
        self.system.cdp.page('T9', 'https://erp.example.org/place_holder', created=True)
        self.locker.tick()
        self.assertIn(('Target.closeTarget', {'targetId': 'T9'}), self.system.cdp.sent)
        self.system.cdp.page('T1', 'https://erp.example.org/')
        self.locker.tick()
        self.assertTrue(self.locker.locked)
        create = [p for m, p in self.system.cdp.sent if m == 'Target.createTarget'][-1]
        self.assertIn('Unlock%20did%20not%20work.', create['url'])

    def test_the_lock_window_ending_ends_the_session_never_unlocks(self):
        self.locked_with_window()
        self.system.proc.code = 0
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'])
        self.assertEqual(tclock.locked_pid(self.state), 4242)       # still locked until the kiosk has started again
        self.locker.tick()
        self.assertTrue(self.locker.locked)
        self.now[0] += lockd.ENDING_SECONDS + 1
        self.locker.tick()
        self.assertFalse(self.locker.locked)
        self.assertIsNone(tclock.locked_pid(self.state))
        self.assertNotIn('mode default; workspace desk', self.system.sway_cmds)
        self.assertEqual(self.system.sway_cmds[-1], 'mode default')     # the lock's mode is left, the workspace not

    def test_the_lock_window_gone_or_never_there_ends_the_session(self):
        self.locked_with_window()
        self.system.views_ = [{'id': 5, 'pid': 1, 'focused': True, 'fullscreen': False}]
        self.locker.tick()
        self.assertEqual(self.system.ended, [])
        self.now[0] += lockd.WINDOW_GONE + 1
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'])
        other = FakeSystem()
        locker = lockd.Locker(other, clock=lambda: self.now[0], settings=lambda: dict(tclock.DEFAULTS),
                              state=os.path.join(self.tmp.name, 'l2'))
        locker.now()
        self.now[0] += lockd.WINDOW_WAIT + 1
        locker.cover_round()
        locker.tick()
        self.assertEqual(other.ended, ['unknown'])

    def test_something_else_in_front_is_put_back(self):
        self.locked_with_window()
        self.system.sway_cmds.clear()
        self.system.views_ = [{'id': 5, 'pid': 1, 'focused': True, 'fullscreen': True},
                              {'id': 9, 'pid': 4242, 'focused': False, 'fullscreen': True}]
        self.locker.tick()
        self.assertEqual(self.system.sway_cmds, ['[con_id=9] focus'])
        self.system.sway_cmds.clear()
        self.system.views_ = [{'id': 9, 'pid': 4242, 'focused': False, 'fullscreen': True},
                              {'id': 11, 'pid': 4242, 'focused': True, 'fullscreen': False}]   # its passkey dialog
        self.locker.tick()
        self.assertEqual(self.system.sway_cmds, [])

    def test_a_lock_found_at_start_ends_the_session(self):
        tclock.write_state(4242, self.state)
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'])

    def test_idle_locks_then_ends_the_session(self):
        self.system.idle = 15 * 60
        self.locker.tick()
        self.assertTrue(self.locker.locked)
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        self.assertEqual(self.system.ended, ['idle'])

    def test_the_lock_covers_every_monitor_in_one_command(self):
        self.assertEqual(lockd.LOCK_SWAY, 'mode thinclient-lock; workspace personal; '
                                          'workspace thinclient-lock-2; workspace desk; workspace thinclient-lock')
        self.assertEqual(lockd.lock_sway(
            [{'name': 'A', 'active': True}, {'name': 'B', 'active': True, 'focused': True}],
            [{'name': 'desk', 'output': 'A'}, {'name': '1', 'output': 'B'}]),
            'mode thinclient-lock; focus output "B"; workspace "thinclient-lock-B"; '
            'focus output "A"; workspace thinclient-lock')
        self.assertEqual(lockd.lock_sway([], []), lockd.LOCK_SWAY)          # the monitors not known
        self.assertNotIn('global', lockd.LOCK_SWAY)
        for profile in ('work', 'personal'):        # the idle lock (and Win+L, the same lock_screen)
            system = FakeSystem()
            system.model = SwayModel({'A': 'desk', 'B': 'personal' if profile == 'personal' else '1'}, 'B')
            system.cur, system.idle = {'user': 'asha@example.org', 'profile': profile}, 15 * 60
            locker = lockd.Locker(system, clock=lambda: 1000.0, settings=lambda: dict(tclock.DEFAULTS),
                                  state=os.path.join(self.tmp.name, f'locked-{profile}'))
            locker.tick()
            self.assertTrue(locker.locked)
            self.assertEqual(system.sway_cmds[0], lockd.lock_sway(*SwayModel(
                {'A': 'desk', 'B': 'personal' if profile == 'personal' else '1'}, 'B').outputs_and_workspaces()))
            self.assertEqual(system.model.shown, {'A': 'thinclient-lock', 'B': 'thinclient-lock-B'}, profile)
            # owner, 29 December 2026: "keep End only": no Personal bar to hide; tcpersonal-end takes End away
            self.assertEqual(system.model.bars, [], profile)

    def test_personal_shown_again_as_end_goes_is_covered_at_the_lock(self):
        # live, 31 December 2026: with Personal on the second monitor, Personal showed again there for about a second
        # after the lock command (sway gives the focus back to the window behind End when End's surface goes). End now
        # goes right after the lock command, and a cover round follows at once
        for when in (0, 1):                     # End's surface goes at the lock, or only at a later round
            system = FakeSystem()
            system.model = SwayModel({'A': 'desk', 'B': 'personal'}, 'B')
            system.cur, system.idle = {'user': 'asha@example.org', 'profile': 'personal'}, 15 * 60
            calls = []

            def away(seconds=None, system=system, calls=calls, when=when):
                calls.append(list(system.sway_cmds))
                if len(calls) - 1 == when:
                    system.model.switch('personal')     # Personal's window gets the focus back: shown on B
                return True
            system.end_away = away
            locker = lockd.Locker(system, clock=lambda: 1000.0, settings=lambda: dict(tclock.DEFAULTS),
                                  state=os.path.join(self.tmp.name, f'flash-{when}'))
            locker.tick()
            self.assertTrue(locker.locked)
            self.assertTrue(calls[0] and calls[0][0].startswith('mode thinclient-lock'), calls[0])     # after the lock command
            self.assertTrue(all(lockd.lock_own(ws) for ws in system.model.shown.values()), (when, system.model.shown))

    def test_a_window_left_on_the_lock_workspace_is_moved_away_at_the_next_lock(self):
        # live, 31 December 2026 (run A): a Guest pop-up opened while locked stayed on the lock's workspace after the
        # unlock and was on the screen beside the lock window at the next lock
        self.system.personal_uid = 2001
        self.system.views_ = [{'id': 5, 'pid': 1, 'uid': 1000, 'workspace': 'desk'},
                              {'id': 31, 'pid': 77, 'uid': 2001, 'workspace': 'thinclient-lock'},
                              {'id': 32, 'pid': 78, 'uid': 1000, 'workspace': 'thinclient-lock-B'}]
        self.locker.now()
        self.assertEqual(self.system.sway_cmds[0], lockd.LOCK_SWAY + '; [con_id=31] move container to workspace '
                         'personal; [con_id=32] move container to workspace desk')

    def test_a_window_opened_while_locked_is_moved_off_the_lock_workspace(self):
        self.locked_with_window()
        self.system.personal_uid = 2001
        self.system.sway_cmds.clear()
        self.system.views_ = [{'id': 5, 'pid': 1, 'uid': 1000, 'workspace': 'desk'},
                              {'id': 9, 'pid': 4242, 'uid': 1000, 'workspace': 'thinclient-lock', 'fullscreen': True,
                               'focused': False},
                              {'id': 40, 'pid': 77, 'uid': 2001, 'workspace': 'thinclient-lock', 'focused': True}]
        self.locker.tick()
        self.assertEqual(self.system.sway_cmds[0], '[con_id=40] move container to workspace personal')
        self.assertIn('[con_id=9] focus', self.system.sway_cmds[-1])     # the lock window has the keyboard again

    def test_stray_windows_are_only_others_on_the_lock_workspaces(self):
        views = [{'id': 1, 'pid': 10, 'uid': 5, 'workspace': 'thinclient-lock'},
                 {'id': 2, 'pid': 11, 'uid': 6, 'workspace': 'thinclient-lock-Virtual-2-2'},
                 {'id': 3, 'pid': 12, 'uid': 6, 'workspace': 'personal'},
                 {'id': 4, 'pid': 13, 'uid': 6, 'workspace': 'thinclient-locked'}]
        stray, command = lockd.stray_sway(views, own_pid=10, personal_uid=6)
        self.assertEqual([v['id'] for v in stray], [2])
        self.assertEqual(command, '[con_id=2] move container to workspace personal')
        self.assertEqual(lockd.stray_sway([], None, None), ([], ''))

    def test_the_idle_end_covers_every_monitor_too(self):
        # tick(): past the session's idle end while not locked, the screen goes out of sight before the session ends
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        self.assertEqual(self.system.sway_cmds, [lockd.LOCK_SWAY])
        self.assertEqual(self.system.ended, ['idle'])

    def model_cases(self):
        # (what each monitor shows, the focused one, workspaces with windows not shown, the profile)
        return [({'A': 'desk'}, 'A', (), 'work'),                                   # one monitor
                ({'A': 'desk', 'B': '1'}, 'B', (), 'work'),                         # the last click on the second
                ({'A': 'desk', 'B': 'personal'}, 'B', (), 'personal'),              # Personal on the second monitor
                ({'A': 'desk', 'B': 'personal'}, 'A', (), 'personal'),
                ({'A': 'personal', 'B': '1'}, 'B', (('desk', 'A'),), 'personal'),   # Personal over the Desk, click B
                ({'A': 'desk', 'B': 'personal', 'C': '1'}, 'C', (), 'personal'),    # three monitors
                ({'A': '1', 'B': 'desk', 'C': 'personal'}, 'A', (), 'personal'),
                ({'A': 'desk', 'B': '1', 'C': 'thinclient-lock-B'}, 'C', (), 'work')]   # an old empty one on C

    def test_the_lock_command_leaves_no_monitor_showing_the_desk_or_personal(self):
        for shown, focus, hidden, _profile in self.model_cases():
            sway = SwayModel(shown, focus, hidden)
            command = lockd.lock_sway(*sway.outputs_and_workspaces())
            steps = []
            for part in command.split('; '):        # no step on the way shows the Desk or Personal anywhere new
                sway.run(part)
                steps.append(dict(sway.shown))
            self.assertFalse({'desk', 'personal'} & set(sway.shown.values()), (shown, focus, sway.shown))
            self.assertTrue(all(lockd.lock_own(ws) for ws in sway.shown.values()), (shown, sway.shown))
            desk_on = dict(hidden).get('desk') or [m for m, ws in shown.items() if ws == 'desk'][0]
            self.assertEqual(sway.shown[desk_on], 'thinclient-lock', (shown, focus, sway.shown))
            self.assertEqual(sway.focus, desk_on, 'the lock window opens on the focused monitor: the Desk\'s')
            self.assertEqual(lockd.cover_sway(sway.outputs(), sway.workspaces()), ([], ''))
            for i, step in enumerate(steps):
                for mon, ws in step.items():
                    if ws in ('desk', 'personal'):
                        self.assertEqual(shown.get(mon), ws, (shown, 'step', i, step))

    def test_the_unlock_gives_every_monitor_back_what_it_showed(self):
        self.assertEqual(lockd.unlock_sway('work'), 'mode default; workspace desk')
        self.assertEqual(lockd.unlock_sway('personal'),
                         'mode default; workspace desk; workspace personal')
        self.assertEqual(lockd.unlock_sway('work', ['B']), 'mode default; output "B" power on; workspace desk')
        for before, focus, hidden, profile in self.model_cases():
            sway = SwayModel(before, focus, hidden)
            sway.run(lockd.lock_sway(*sway.outputs_and_workspaces()))
            sway.run(lockd.unlock_sway(profile))
            for mon, ws in before.items():
                if ws in ('desk', 'personal'):          # what the person had on each monitor is back
                    self.assertEqual(sway.shown[mon], ws, (before, profile, sway.shown))
                else:                                   # an empty one stays empty (the lock's own, or as it was)
                    self.assertNotIn(sway.shown[mon], ('desk', 'personal'), (before, profile, sway.shown))
            self.assertEqual(sway.bars, [], (before, profile))           # no bar shown or hidden by the lock

    def locked_on(self, sway, profile='work'):
        self.system.model = sway
        self.system.cur = {'user': 'asha@example.org', 'profile': profile}
        self.locked_with_window()
        self.assertTrue(all(lockd.lock_own(ws) for ws in sway.shown.values()), sway.shown)

    def test_a_monitor_that_comes_back_while_locked_is_covered_again(self):
        for gone in ('B', 'A'):                     # Personal's monitor, then the Desk's (the lock window's)
            self.setUp()
            sway = SwayModel({'A': 'desk', 'B': 'personal'}, 'B')
            self.locked_on(sway, 'personal')
            sway.unplug(gone)
            self.locker.cover_round()
            sway.plug(gone)                         # sway puts the workspaces made on it back, and shows one
            self.assertIn(sway.shown[gone], ('desk', 'personal'))
            self.locker.cover_round()               # the cover's thread, at sway's output event
            self.assertTrue(all(lockd.lock_own(ws) for ws in sway.shown.values()), (gone, sway.shown))
            if gone == 'A':                         # the lock window's workspace, shown where it is
                self.assertEqual(sway.shown['A'], 'thinclient-lock')
            self.assertEqual(sway.off, set())

    def test_the_cover_does_not_wait_for_a_round_that_hangs(self):
        sway = SwayModel({'A': 'desk', 'B': 'personal'}, 'B')
        self.locked_on(sway, 'personal')
        stalled, entered = threading.Event(), threading.Event()

        def presence():                             # the network hangs (thinclient-profile-ctl does not answer)
            entered.set()
            stalled.wait(10)
            return {'signed_in': True, 'idle_seconds': 0}
        self.system.presence = presence
        round_ = threading.Thread(target=self.locker.tick, daemon=True)
        round_.start()
        self.assertTrue(entered.wait(5))            # the round holds the lock's main lock, waiting
        sway.unplug('B')
        sway.plug('B')
        self.assertEqual(sway.shown['B'], 'personal')
        done = threading.Thread(target=self.locker.cover_round, daemon=True)
        done.start()
        done.join(2)
        self.assertFalse(done.is_alive(), 'the cover waited for the hanging round')
        self.assertTrue(all(lockd.lock_own(ws) for ws in sway.shown.values()), sway.shown)
        self.assertEqual(sway.focus, sway.where['thinclient-lock'], 'the keyboard back on the lock window\'s monitor')
        self.assertTrue(self.system.sway_cmds[-1].endswith('workspace "thinclient-lock"'), self.system.sway_cmds[-1])
        stalled.set()
        round_.join(5)

    def test_the_cover_gives_the_keyboard_back_to_the_lock_window(self):
        outputs = [{'name': 'A', 'active': True, 'current_workspace': 'thinclient-lock'},
                   {'name': 'B', 'active': True, 'current_workspace': '1', 'focused': True}]
        workspaces = [{'name': 'thinclient-lock', 'output': 'A'}, {'name': '1', 'output': 'B'}]
        self.assertEqual(lockd.cover_sway(outputs, workspaces),
                         (['B'], 'focus output "B"; workspace "thinclient-lock-B"; workspace "thinclient-lock"'))
        no_window = [w for w in workspaces if w['name'] != 'thinclient-lock']
        self.assertEqual(lockd.cover_sway(outputs, no_window)[1], 'focus output "B"; workspace "thinclient-lock-B"')
        outputs[1]['current_workspace'] = 'thinclient-lock-B'
        # a click on the covered monitor B took the keyboard there: back to the lock window
        self.assertEqual(lockd.cover_sway(outputs, workspaces), ([], 'workspace "thinclient-lock"'))
        outputs[1]['focused'], outputs[0]['focused'] = False, True
        self.assertEqual(lockd.cover_sway(outputs, workspaces), ([], ''))      # nothing to cover: nothing sent

    def test_a_lock_workspace_with_a_foreign_window_does_not_count_as_covered(self):
        # live, 31 December 2026 (run A): Guest's pop-up on the lock's workspace beside the lock window; the cover
        # counted the monitor covered because it showed a lock workspace
        outputs = [{'name': 'Virtual-1', 'active': True, 'current_workspace': 'thinclient-lock-Virtual-1'},
                   {'name': 'Virtual-2', 'active': True, 'current_workspace': 'thinclient-lock', 'focused': True}]
        workspaces = [{'name': 'thinclient-lock-Virtual-1', 'output': 'Virtual-1'},
                      {'name': 'thinclient-lock', 'output': 'Virtual-2'}]
        views = [{'id': 9, 'pid': 4242, 'uid': 1000, 'workspace': 'thinclient-lock'},
                 {'id': 40, 'pid': 77, 'uid': 2001, 'workspace': 'thinclient-lock'}]
        self.assertEqual(lockd.cover_sway(outputs, workspaces, views, own_pid=4242, personal_uid=2001),
                         (['Virtual-2'], '[con_id=40] move container to workspace personal; workspace "thinclient-lock"'))
        # only the lock's own window there: covered
        self.assertEqual(lockd.cover_sway(outputs, workspaces, views[:1], own_pid=4242, personal_uid=2001), ([], ''))
        # a foreign window on the empty cover workspace of the other monitor: that monitor is not covered either
        other = [{'id': 41, 'pid': 78, 'uid': 1000, 'workspace': 'thinclient-lock-Virtual-1'}]
        self.assertEqual(lockd.cover_sway(outputs, workspaces, views[:1] + other, own_pid=4242, personal_uid=2001)[0],
                         ['Virtual-1'])

    def test_the_cover_round_moves_a_foreign_window_off_the_lock_workspace(self):
        self.locked_with_window()
        self.system.personal_uid = 2001
        self.system.model = SwayModel({'A': 'thinclient-lock', 'B': 'thinclient-lock-B'}, 'A')
        self.system.sway_cmds.clear()
        self.system.views_ = [{'id': 9, 'pid': 4242, 'uid': 1000, 'workspace': 'thinclient-lock'},
                              {'id': 40, 'pid': 77, 'uid': 2001, 'workspace': 'thinclient-lock'}]
        said = []
        with mock.patch.object(tclock, 'log', said.append):
            self.locker.cover_round()
        self.assertIn('[con_id=40] move container to workspace personal', self.system.sway_cmds[0])
        self.assertTrue(any('covered again' in x for x in said), said)

    def test_the_monitor_with_the_lock_window_is_never_switched_off(self):
        # review of the join, 31 December 2026: foreign windows that keep coming onto the lock's workspace are moved
        # away each round; the monitor with the Unlock button stays on
        self.locked_with_window()
        self.system.personal_uid = 2001
        self.system.model = SwayModel({'A': 'thinclient-lock', 'B': 'thinclient-lock-B'}, 'A')
        self.system.views_ = [{'id': 9, 'pid': 4242, 'uid': 1000, 'workspace': 'thinclient-lock'},
                              {'id': 40, 'pid': 77, 'uid': 2001, 'workspace': 'thinclient-lock'}]
        self.system.sway_cmds.clear()
        with mock.patch.object(tclock, 'log', lambda *_: None):
            self.locker.cover_round()
            self.now[0] += lockd.UNCOVERED_SECONDS + 1
            self.locker.cover_round()
        self.assertFalse(any('power off' in c for c in self.system.sway_cmds), self.system.sway_cmds)
        self.assertEqual(self.locker.powered_off, set())
        self.assertIn('[con_id=40] move container to workspace personal', self.system.sway_cmds[-1])

    def test_the_lock_workspace_monitor_showing_something_else_is_still_switched_off(self):
        # the lock's workspace lies on A, but A shows the Desk and sway takes no cover command there: A is switched
        # off after the time, as any monitor that stays uncovered
        now = self.now
        sway = SwayModel({'A': 'desk', 'B': 'personal'}, 'B')
        self.locked_on(sway, 'personal')
        self.assertEqual(sway.where.get('thinclient-lock'), 'A')
        sway.shown['A'] = 'desk'
        sway.stuck.add('A')
        with mock.patch.object(tclock, 'log', lambda *_: None):
            self.locker.cover_round()
            self.assertEqual(sway.off, set())
            now[0] += lockd.UNCOVERED_SECONDS
            self.locker.cover_round()
        self.assertIn('A', sway.off)

    def test_a_monitor_that_stays_uncovered_is_switched_off_until_the_unlock(self):
        now = self.now
        sway = SwayModel({'A': 'desk', 'B': 'personal'}, 'B')
        self.locked_on(sway, 'personal')
        sway.unplug('B')
        sway.plug('B')
        sway.stuck.add('B')                         # sway does not take the workspace switch there
        logged = []
        with mock.patch.object(tclock, 'log', logged.append):
            for _ in range(4):                      # four times a second
                self.locker.cover_round()
            self.assertEqual(sway.off, set())
            now[0] += lockd.UNCOVERED_SECONDS
            self.locker.cover_round()
            self.assertEqual(sway.off, {'B'})
            sway.off.discard('B')                   # input after the idle time: swayidle lights every monitor again
            self.locker.cover_round()
            self.assertEqual(sway.off, {'B'}, 'switched off again, by what sway says of its power')
            self.locker.cover_round()
        covered = [ln for ln in logged if 'covered again' in ln]
        self.assertEqual(len(covered), 1, logged)  # in the log once, not each round
        self.assertEqual(self.system.ended, [], 'the session is kept')
        self.locker._unlock()
        self.assertEqual(sway.off, set())
        self.assertIn('output "B" power on', self.system.sway_cmds[-1])
        sway.stuck.clear()
        sway.shown['B'] = 'personal'
        self.locker.cover_round()                   # after the unlock the cover is off: Personal stays
        self.assertEqual(sway.shown['B'], 'personal')

    def test_a_refused_unlock_is_sent_again_each_round_then_the_session_ends(self):
        self.locked_with_window()
        answers = []
        sent = []

        def sway(command):
            sent.append(command)
            return answers.pop(0) if answers else False
        self.system.sway = sway
        answers[:] = [False, True]
        self.locker._unlock()
        self.assertTrue(self.locker.locked, 'not let go while sway refuses')
        self.assertIsNotNone(tclock.locked_pid(self.state))
        self.locker.tick()                          # the next round: taken
        self.assertFalse(self.locker.locked)
        self.assertIsNone(tclock.locked_pid(self.state))
        self.assertEqual(sent, ['mode default; workspace desk'] * 2)
        self.setUp()
        self.locked_with_window()
        self.system.sway = lambda command: False    # never taken
        covering = []
        self.system.on_end = lambda: covering.append(self.locker.covering)
        self.locker._unlock()
        self.assertFalse(self.locker.covering)
        for _ in range(3):
            self.now[0] += lockd.UNLOCK_RETRY_SECONDS / 3 + 0.1
            self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'], 'after about 10 s the session ends: the sign-in page comes')
        self.assertEqual(covering, [True], 'covered again while the session ends')

    def test_the_cover_stays_on_until_the_kiosk_starts_again(self):
        seen = []
        self.system.on_end = lambda: seen.append(self.locker.covering)
        for how in ('locked', 'idle end', 'restart'):
            self.setUp()
            seen.clear()
            self.system.on_end = lambda: seen.append(self.locker.covering)
            sway = SwayModel({'A': 'desk', 'B': 'personal'}, 'B')
            self.system.model = sway
            self.system.cur = {'user': 'asha@example.org', 'profile': 'personal'}
            if how == 'locked':                     # the session's idle end while locked
                self.locked_with_window()
                self.system.idle = 60 * 60 + 60
            elif how == 'idle end':                 # past the idle end while not locked
                self.system.idle = 60 * 60 + 60
            else:                                   # the service starting while the screen was locked
                tclock.write_state(4242, self.state)
            self.locker.tick()
            self.assertEqual(self.system.ended, ['idle' if how != 'restart' else 'unknown'], how)
            self.assertEqual(seen, [True], f'{how}: the cover is on while the session ends')
            self.assertFalse(self.locker.covering, f'{how}: off just before the kiosk starts again')
            self.assertTrue(all(lockd.lock_own(ws) for ws in sway.shown.values()), (how, sway.shown))

    def test_a_monitor_the_cover_cannot_reach_is_tried_every_quarter_second_only(self):
        sway = SwayModel({'A': 'desk', 'B': 'personal'}, 'B')
        self.locked_on(sway, 'personal')
        sway.unplug('B')
        sway.plug('B')
        sway.stuck.add('B')
        sent = len(self.system.sway_cmds)
        for _ in range(5):                          # its own events wake the cover at once
            self.locker.cover_round()
        tries = [c for c in self.system.sway_cmds[sent:] if 'thinclient-lock-B' in c]
        self.assertEqual(len(tries), 1, tries)
        self.now[0] += lockd.COVER_SECONDS
        self.locker.cover_round()
        self.assertEqual(len([c for c in self.system.sway_cmds[sent:] if 'thinclient-lock-B' in c]), 2)
        sway.off.add('B')                           # dark: not tried
        self.now[0] += lockd.COVER_SECONDS
        self.locker.cover_round()
        self.assertEqual(len([c for c in self.system.sway_cmds[sent:] if 'thinclient-lock-B' in c]), 2)

    def test_a_refused_unlock_from_the_passkey_does_not_break_the_round(self):
        self.locked_with_window()
        self.system.cdp.cookies = [{'name': 'authentik_session', 'value': 'abc', 'domain': 'sso.example.org'}]
        self.system.me = {'user': {'pk': 7, 'email': 'asha@example.org'}}
        self.system.sway = lambda command: False
        self.system.cdp.page('T1', 'https://sso.example.org/api/v3/core/users/me/')
        logged = []
        with mock.patch.object(tclock, 'log', logged.append):
            self.round_only()                       # no error: the round stops at the refused unlock
        self.assertIsNotNone(self.locker.unlocking)
        self.assertTrue(self.locker.locked)
        self.assertFalse([ln for ln in logged if 'unlocked by' in ln], 'not "unlocked" before sway took it')
        self.system.sway = lambda command: True
        with mock.patch.object(tclock, 'log', logged.append):
            self.round_only()
        self.assertFalse(self.locker.locked)
        self.assertTrue([ln for ln in logged if 'unlocked by the signed-in person' in ln])

    def test_a_cover_that_stops_ends_the_session(self):
        self.locked_with_window()
        self.now[0] += lockd.COVER_STALE_SECONDS + 1    # no cover round has finished since
        self.round_only()
        self.assertEqual(self.system.ended, ['unknown'])

    def test_the_still_picture_shows_from_the_lock_until_the_lock_window_is_there(self):
        # owner, 1 January 2027: "a": the logo and "Locked. One moment." while the lock page starts
        self.locker.set_name('asha@example.org', 'Asha Rao')
        self.assertEqual(self.locker.now(), {'locked': True})
        self.assertEqual((self.system.pictures_on, self.system.pictures_off), (1, 0))
        self.assertGreaterEqual(self.system.picture_after, 1, 'after the lock command: the Desk is out of sight first')
        self.locker.tick()
        self.assertEqual(self.system.pictures_off, 0, 'no lock window yet')
        self.now[0] += lockd.RESTART_SECONDS + 1
        self.locker.tick()
        self.assertEqual(len(self.system.started_urls), 2)
        self.assertEqual((self.system.pictures_on, self.system.pictures_off), (1, 0), 'kept while its browser restarts')
        self.system.cdp.page('T1', self.system.started_urls[0], created=True)
        self.system.views_ = [{'id': 9, 'pid': 4242, 'focused': False, 'fullscreen': False}]
        self.locker.tick()
        self.assertEqual((self.system.pictures_on, self.system.pictures_off), (1, 1), 'the lock window takes its place')
        self.locker.tick()
        self.assertEqual((self.system.pictures_on, self.system.pictures_off), (1, 1))

    def test_the_still_picture_goes_when_the_session_ends_and_never_comes_at_the_idle_end(self):
        self.assertEqual(self.locker.now(), {'locked': True})
        self.now[0] += lockd.WINDOW_WAIT + 1
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'])
        self.assertEqual((self.system.pictures_on, self.system.pictures_off), (1, 1), 'plain grey while it ends')
        other = FakeSystem()
        other.idle = 60 * 60 + 60
        locker = lockd.Locker(other, clock=lambda: self.now[0], settings=lambda: dict(tclock.DEFAULTS),
                              state=self.state + '-2')
        locker.tick()
        self.assertEqual(other.ended, ['idle'])
        self.assertEqual(other.pictures_on, 0, 'the session\'s idle end is no lock')

    def test_a_picture_that_cannot_start_leaves_the_lock_as_it_was(self):
        self.system.picture_fails = True
        said = []
        with mock.patch.object(tclock, 'log', said.append):
            self.assertEqual(self.locker.now(), {'locked': True})
        self.assertEqual(len(self.system.started_urls), 1)
        self.assertIn('lock: the picture while the lock page starts could not start (OSError)', said)

    def test_the_lock_browser_starts_once_more_when_its_page_does_not_come(self):
        self.locker.set_name('asha@example.org', 'Asha Rao')
        self.assertEqual(self.locker.now(), {'locked': True})
        self.now[0] += lockd.RESTART_SECONDS + 1
        self.locker.tick()
        self.assertEqual(len(self.system.started_urls), 2)
        self.assertEqual(self.system.started_urls[0], self.system.started_urls[1])
        self.assertEqual(self.system.ended, [])
        self.now[0] += 20
        self.locker.tick()
        self.assertEqual(len(self.system.started_urls), 2, 'once only')
        self.now[0] += lockd.WINDOW_WAIT
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'], 'WINDOW_WAIT still counts from the lock')

    def test_the_cover_reads_at_most_a_few_events_at_once(self):
        class Endless:
            reads = 0

            def wait(self, seconds):
                return True

            def receive(self):
                Endless.reads += 1
                return 0, {}
        system = object.__new__(lockd.System)
        system.events = Endless()
        self.assertTrue(system.wait_change(0.25))
        self.assertLessEqual(Endless.reads, lockd.EVENTS_MAX + 1)

    def test_the_cover_still_runs_when_waiting_for_sway_fails(self):
        rounds = []

        class Broken:
            def wait_change(self, seconds):
                raise ValueError('broken')

        class Covering:
            def cover_round(self):
                rounds.append(1)
        with mock.patch.object(lockd.time, 'sleep', lambda s: None):
            lockd.cover_once(Broken(), Covering())
        self.assertEqual(rounds, [1])

    def end_with_kiosk_states(self, states, kill_works=True, clock=None):
        """end_session with the kiosk's (ActiveState, MainPID) read in this order (the last one repeats); after a
        SIGKILL through systemd the states go on from the marker 'killed' in the list. The calls, the log, and
        end_session's answer."""
        calls, states, logged, result, last = [], list(states), [], {}, [None]

        class Profile:
            def call(self, verb, args=None):
                calls.append(('profile', verb))
                return {}, None

        def run(command, **kw):
            if command[:2] == ['systemctl', 'show']:
                if states[0] == 'killed':           # not killed yet: the last state again
                    state = last[0]
                else:
                    state = last[0] = states.pop(0) if len(states) > 1 else states[0]
                if state is None:
                    raise subprocess_timeout()
                calls.append(('show', state[0]))
                return mock.Mock(stdout=f'MainPID={state[1]}\nActiveState={state[0]}\n')
            calls.append(tuple(command))
            if command[:2] == ['systemctl', 'kill']:
                if not kill_works:
                    return mock.Mock(returncode=1)
                while len(states) > 1 and states[0] != 'killed':
                    states.pop(0)
                if len(states) > 1 and states[0] == 'killed':
                    states.pop(0)
            return mock.Mock(returncode=0)

        def subprocess_timeout():
            return lockd.subprocess.TimeoutExpired('systemctl', 10)
        system = object.__new__(lockd.System)
        system.profile = Profile()
        system.kiosk_left = lambda old_pid, whole=True: False     # ('inactive', 0) and the like: nothing of it left
        system.clear_scope = lambda: setattr(self, 'cleared_at', len(calls))
        self.cleared_at = None
        ticks = iter(range(0, 100000, 7)) if clock is None else clock
        with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep'), \
                mock.patch.object(lockd.time, 'monotonic', lambda: next(ticks)), \
                mock.patch.object(lockd.tclock, 'log', logged.append), \
                mock.patch.object(lockd.os, 'kill', lambda pid, sig: calls.append(('kill', pid, sig))):
            result['ended'] = system.end_session('idle', before_restart=lambda: calls.append('cover off'))
        return calls, logged, result['ended']

    START = ('systemctl', 'start', '--no-block', 'thinclient-kiosk.service')

    def test_the_kiosk_stops_before_the_cover_goes_and_then_starts(self):
        calls, logged, ended = self.end_with_kiosk_states([('active', 41), ('inactive', 0)])
        self.assertEqual(calls, [('profile', 'end'), ('show', 'active'), ('systemctl', 'stop', lockd.KIOSK_UNIT),
                                 ('show', 'inactive'), 'cover off', self.START])
        self.assertTrue(ended)
        self.assertEqual(logged, [])
        self.assertEqual(self.cleared_at, calls.index('cover off'), 'the ended session cleared just before the cover')

    def test_a_stop_cut_short_keeps_the_cover_until_the_old_sway_is_gone(self):
        # The profile service's own restart replaced the stop job: `systemctl stop` came back while the kiosk was still
        # stopping. The cover goes only once it has stopped (or failed), or runs a new main process.
        for last in (('inactive', 0), ('failed', 0), ('active', 57), ('activating', 57)):
            calls, _logged, ended = self.end_with_kiosk_states([('active', 41), ('deactivating', 41),
                                                                ('deactivating', 41), ('activating', 0), last])
            shows = [c[1] for c in calls if c[0] == 'show']
            self.assertEqual(shows, ['active', 'deactivating', 'deactivating', 'activating', last[0]], last)
            self.assertEqual(calls[-2:], ['cover off', self.START])
            self.assertTrue(ended)

    def test_a_kiosk_that_does_not_stop_is_killed_and_the_cover_goes_once_it_has_ended(self):
        calls, logged, ended = self.end_with_kiosk_states([('active', 41), ('deactivating', 41), 'killed',
                                                           ('deactivating', 41), ('failed', 0)])
        kill = ('systemctl', 'kill', '--signal=SIGKILL', lockd.KIOSK_UNIT)
        self.assertIn(kill, calls)
        self.assertEqual(calls[-2:], ['cover off', self.START])
        self.assertLess(calls.index(kill), calls.index('cover off'))
        self.assertNotIn('cover off', calls[:calls.index(kill)])          # never uncovered before the kill
        self.assertTrue(ended)
        self.assertEqual(logged, [f'lock: the kiosk did not stop in {lockd.KIOSK_STOP_SECONDS} s; it is killed'])

    def test_when_systemd_cannot_kill_it_the_old_main_process_is_killed(self):
        calls, logged, ended = self.end_with_kiosk_states([('active', 41), ('deactivating', 41)], kill_works=False)
        self.assertIn(('kill', 41, lockd.signal.SIGKILL), calls)
        self.assertIn('lock: systemd did not kill the kiosk; its main process is killed', logged)

    def test_a_kiosk_that_does_not_end_even_when_killed_keeps_the_cover_for_good(self):
        calls, logged, ended = self.end_with_kiosk_states([('active', 41), ('deactivating', 41)])
        self.assertFalse(ended)
        self.assertNotIn('cover off', calls)
        self.assertNotIn(self.START, calls)
        wait = tclock.DEFAULTS['stuck_restart_seconds']
        self.assertEqual(logged, [f'lock: the kiosk did not stop in {lockd.KIOSK_STOP_SECONDS} s; it is killed',
                                  'lock: the kiosk did not end even when killed; the screens stay covered',
                                  f'lock: the kiosk has not ended {wait} s later either'])

    def test_a_main_process_not_known_before_the_stop_is_never_taken_for_a_new_one(self):
        # review of the join, 31 December 2026: systemd silent before the stop (old_pid 0), then the old process seen
        calls, _logged, ended = self.end_with_kiosk_states([None, ('deactivating', 41)])
        self.assertFalse(ended)
        self.assertNotIn('cover off', calls)
        self.assertNotIn(self.START, calls)
        # the same, then inactive: ended
        calls, _logged, ended = self.end_with_kiosk_states([None, ('deactivating', 41), ('inactive', 0)])
        self.assertTrue(ended)
        self.assertIn('cover off', calls)

    def test_a_silent_systemd_keeps_the_cover_for_good(self):
        calls, logged, ended = self.end_with_kiosk_states([None])
        self.assertFalse(ended)
        self.assertNotIn('cover off', calls)
        self.assertNotIn(self.START, calls)
        self.assertNotIn(('kill', 0, lockd.signal.SIGKILL), calls)        # no main process known: nothing killed blind
        self.assertIn('lock: the kiosk did not end even when killed; the screens stay covered', logged)
        self.assertEqual(logged[-1], f"lock: the kiosk has not ended {tclock.DEFAULTS['stuck_restart_seconds']} s "
                                     'later either')

    def test_after_a_stuck_end_the_lock_does_nothing_more_and_stays_covered(self):
        ends = []
        self.system.end_session = lambda reason, before_restart=None, **kw: ends.append(reason) and False
        self.system.idle = 60 * 60 + 60
        for _ in range(3):
            self.locker.tick()
            self.now[0] += 60
        self.assertEqual(ends, ['idle'])                                   # once: nothing is tried again
        self.assertTrue(self.locker.stuck)
        self.assertTrue(self.locker.covering)
        self.assertTrue(self.locker.locked)

    def stuck_end(self, late=None, wait=300, failed_at=None, left=False):
        """end_session with a kiosk that does not stop and does not end when killed; it ends `late` seconds after the
        log says it did not end even when killed (None: never). failed_at: from this many seconds after the start
        systemd says `failed` (its final SIGKILL, about 360 s with the unit's default timeouts), with `left`: processes
        of it still around. (calls, logged, answer, state reads after that log)"""
        now, mark, calls, logged, reads = [0.0], [None], [], [], [0]

        def log(text):
            logged.append(text)
            if 'even when killed' in text:
                mark[0] = now[0]

        def state():
            if mark[0] is not None:
                reads[0] += 1
                if late is not None and now[0] >= mark[0] + late:
                    return 'inactive', 0
            if failed_at is not None and now[0] >= failed_at:
                return 'failed', 0
            return 'deactivating', 41

        def run(command, **kw):
            calls.append(tuple(command))
            return mock.Mock(returncode=0)

        def sleep(seconds):
            now[0] += seconds
        system = object.__new__(lockd.System)
        system.profile = mock.Mock()
        system.profile.call.return_value = ({}, None)
        system.kiosk_state = state
        system.kiosk_left = lambda old_pid, whole=True: left
        with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep', sleep), \
                mock.patch.object(lockd.time, 'monotonic', lambda: now[0]), \
                mock.patch.object(lockd.tclock, 'log', log):
            answer = system.end_session('idle', before_restart=lambda: calls.append('cover off'), stuck_seconds=wait)
        return calls, logged, answer, reads[0]

    def test_a_kiosk_that_ends_just_before_the_restart_ends_the_session_as_usual(self):
        # owner, 1 January 2027 (the server side's request): no restart and no report when it ends inside the wait
        wait = tclock.DEFAULTS['stuck_restart_seconds']
        calls, logged, ended, _reads = self.stuck_end(late=wait - 1, wait=wait)
        self.assertTrue(ended)
        self.assertEqual(calls[-2:], ['cover off', self.START])
        self.assertEqual(logged[-1], 'lock: the kiosk ended late; the session ends as usual')
        self.assertNotIn(f'lock: the kiosk has not ended {wait} s later either', logged)

    def test_the_kiosk_is_looked_at_all_through_the_wait_then_it_is_given_up(self):
        calls, logged, ended, reads = self.stuck_end(late=None, wait=300)
        self.assertFalse(ended)
        self.assertNotIn('cover off', calls)
        self.assertNotIn(self.START, calls)
        self.assertGreaterEqual(reads, 300 / lockd.KIOSK_POLL_SECONDS - 2, 'its end is read all through the wait')
        self.assertEqual(logged[-1], 'lock: the kiosk has not ended 300 s later either')

    def test_failed_with_the_old_kiosk_still_there_is_no_end(self):
        # second reading, 1 January 2027: the kiosk unit has systemd's default stop timeouts, so systemd says `failed`
        # at about 360 s, processes still around after its final SIGKILL; that is no end: report and restart
        calls, logged, ended, _reads = self.stuck_end(failed_at=360, left=True)
        self.assertFalse(ended)
        self.assertNotIn('cover off', calls)
        self.assertNotIn(self.START, calls)
        self.assertEqual(logged[-1], 'lock: the kiosk has not ended 300 s later either')
        # `failed` with nothing of it left: it has ended, the session ends as usual
        calls, logged, ended, _reads = self.stuck_end(failed_at=360, left=False)
        self.assertTrue(ended)
        self.assertEqual(calls[-2:], ['cover off', self.START])
        self.assertEqual(logged[-1], 'lock: the kiosk ended late; the session ends as usual')

    def test_what_is_left_of_the_old_kiosk(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, cg = os.path.join(tmp, 'proc'), os.path.join(tmp, 'cg')

            def process(pid, state, begun, threads=1):
                os.makedirs(os.path.join(proc, str(pid)))
                Path(proc, str(pid), 'stat').write_text(f'{pid} (sway (x)) {state} ' + '1 ' * 16 + f'{threads} 1 '
                                                        + f'{begun} 0 0', encoding='ascii')
            process(41, 'S', 5000)                          # the old sway, wherever it runs (a session scope too)
            process(42, 'Z', 5000)                          # ended, not yet waited for
            process(43, 'S', 9000)                          # the number taken by another program since
            process(45, 'Z', 5000, threads=2)               # its first thread ended, another hangs in the kernel
            answer = {'group': '/system.slice/thinclient-kiosk.service', 'code': 0}

            def run(command, **kw):
                self.assertEqual(command[:3], ['systemctl', 'show', '-p'])
                return mock.Mock(returncode=answer['code'], stdout=answer['group'] + '\n')
            system = object.__new__(lockd.System)
            system.kiosk_sways = lambda: []
            with mock.patch.object(lockd, 'PROC', proc), mock.patch.object(lockd, 'CGROUP_ROOT', cg), \
                    mock.patch.object(lockd.subprocess, 'run', run):
                self.assertEqual(system.process_start(41), 5000)
                self.assertTrue(system.kiosk_left(45), 'a zombie with a thread still there has not ended')
                self.assertTrue(system.running(45))
                self.assertFalse(system.running(42), 'a zombie with one thread has ended')
                self.assertIsNone(system.process_start(44))
                system.old_start = 5000
                self.assertTrue(system.kiosk_left(41), 'its old main process runs')
                self.assertTrue(system.kiosk_left(41, whole=False))
                for pid in (42, 43, 44, 0):                     # a zombie, another program, gone, not known
                    self.assertFalse(system.kiosk_left(pid), pid)           # and no cgroup: systemd removed it
                system.old_start = None
                self.assertTrue(system.kiosk_left(43), 'its start time not known: any process of that number counts')
                os.makedirs(cg + answer['group'])
                Path(cg + answer['group'], 'cgroup.procs').write_text('', encoding='ascii')
                self.assertFalse(system.kiosk_left(0), 'an empty cgroup')
                Path(cg + answer['group'], 'cgroup.procs').write_text('977\n', encoding='ascii')
                self.assertTrue(system.kiosk_left(0), 'a process still in it')
                self.assertFalse(system.kiosk_left(0, whole=False))
                answer['group'] = ''                                         # systemd names none: the usual one
                self.assertTrue(system.kiosk_left(0))
                answer['group'] = '/../etc'
                self.assertTrue(system.kiosk_left(0), 'not one of its cgroups: not known')
                answer['code'] = 1
                self.assertTrue(system.kiosk_left(0), 'systemd does not answer: not known')

    def test_the_kiosk_users_sway_is_looked_for_when_its_main_process_was_not_known(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc, links = os.path.join(tmp, 'proc'), {}

            def process(pid, uid, exe, state='S', threads=1, comm='sway'):
                where = os.path.join(proc, str(pid))
                os.makedirs(where)
                Path(where, 'status').write_text(f'Name:\t{comm}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n', encoding='ascii')
                Path(where, 'stat').write_text(f'{pid} ({comm}) {state} ' + '1 ' * 16 + f'{threads} 1 7 0 0',
                                               encoding='ascii')
                Path(where, 'comm').write_text(comm + '\n', encoding='ascii')
                if exe:
                    links[os.path.join(where, 'exe')] = exe
            process(50, 1001, '/usr/bin/sway')
            process(51, 1001, '/usr/bin/sway (deleted)')                    # after an update
            process(52, 1001, '/usr/bin/chromium', comm='chromium')
            process(53, 0, '/usr/bin/sway')                                 # not the kiosk user's
            process(54, 1001, None, state='Z')                             # a zombie: no exe; ended
            process(55, 1001, None, state='Z', threads=2)                  # a zombie with a thread still there
            os.makedirs(os.path.join(proc, 'self'))

            def readlink(path):
                if path in links:
                    return links[path]
                raise FileNotFoundError(path)
            system = object.__new__(lockd.System)
            system.kiosk = mock.Mock(pw_uid=1001)
            done = mock.Mock(returncode=0, stdout='\n')
            with mock.patch.object(lockd, 'PROC', proc), mock.patch.object(lockd, 'CGROUP_ROOT', tmp + '/cg'), \
                    mock.patch.object(lockd.os, 'readlink', readlink), \
                    mock.patch.object(lockd.subprocess, 'run', return_value=done):
                self.assertEqual(sorted(system.kiosk_sways()), [50, 51, 55])
                self.assertTrue(system.kiosk_left(0), 'a sway of the kiosk user still runs')
                self.assertTrue(system.kiosk_left(0, whole=False), 'also without the cgroup')
                for pid in (50, 51, 55):
                    links.pop(os.path.join(proc, str(pid), 'exe'), None)
                    Path(proc, str(pid), 'comm').write_text('other\n', encoding='ascii')
                self.assertEqual(system.kiosk_sways(), [])
                self.assertFalse(system.kiosk_left(0), 'none left, and no cgroup')
            system.kiosk = None
            self.assertEqual(system.kiosk_sways(), [0], 'the kiosk user not known: counted as left')

    def test_the_old_kiosks_session_scope_is_read_before_the_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = os.path.join(tmp, 'proc')
            for pid, group in ((60, '/user.slice/user-1001.slice/session-4.scope'),
                               (61, '/system.slice/thinclient-kiosk.service'),
                               (62, '/user.slice/user-1002.slice/session-4.scope'),
                               (63, '/user.slice/user-1001.slice/session-4.scope/../../x'),
                               (64, '/user.slice/user-1001.slice/user@1001.service/app.slice')):
                os.makedirs(os.path.join(proc, str(pid)))
                Path(proc, str(pid), 'cgroup').write_text(f'0::{group}\n', encoding='ascii')
            system = object.__new__(lockd.System)
            system.kiosk = mock.Mock(pw_uid=1001)
            with mock.patch.object(lockd, 'PROC', proc):
                self.assertEqual(system.session_scope(60), '/user.slice/user-1001.slice/session-4.scope')
                for pid in (61, 62, 63, 64, 65, 0):
                    self.assertIsNone(system.session_scope(pid), pid)

    def ended_system(self, profile_error=None, states=(('active', 41), ('inactive', 0))):
        """A System for end_session and late_end, its profile call failing with `profile_error`; (system, calls)."""
        calls, states = [], list(states)

        class Profile:
            def call(self, verb, args=None):
                calls.append(('profile', verb))
                if profile_error is not None:
                    raise profile_error
                return {}, None

        def run(command, **kw):
            calls.append(tuple(command))
            return mock.Mock(returncode=0)
        system = object.__new__(lockd.System)
        system.profile = Profile()
        system.kiosk_state = lambda: states.pop(0) if len(states) > 1 else states[0]
        system.kiosk_left = lambda old_pid, whole=True: False
        system.session_scope = lambda pid: None
        system.boot_ticks = lambda: 200
        return system, calls, run

    def test_a_profile_service_that_does_not_answer_does_not_keep_the_kiosk_running(self):
        for error in (TimeoutError('timed out'), ConnectionResetError('broken'), lockd.CtlError('failed', 'x', 502)):
            system, calls, run = self.ended_system(profile_error=error)
            system.stuck_pid, system.old_start, system.old_scope = 41, 5000, '/earlier'     # a first end's values
            with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep'), \
                    mock.patch.object(lockd.tclock, 'log'):
                ended = system.end_session('idle', before_restart=lambda: calls.append('cover off'))
            self.assertTrue(ended, error)
            self.assertIn(('systemctl', 'stop', lockd.KIOSK_UNIT), calls, 'stopped all the same')
            self.assertEqual(calls[-2:], ['cover off', self.START])
            self.assertEqual((system.stuck_pid, system.old_scope), (41, None), 'this end\'s own values')

    def test_a_failure_before_the_old_kiosk_is_read_leaves_no_earlier_values_for_the_last_look(self):
        system, calls, run = self.ended_system(profile_error=ValueError('an answer that cannot be read'),
                                               states=(('active', 77),))
        system.stuck_pid, system.old_start, system.old_scope = 41, 5000, '/earlier'     # 41 is long gone
        with self.assertRaises(ValueError):
            system.end_session('idle', before_restart=lambda: calls.append('cover off'))
        self.assertEqual((system.stuck_pid, system.old_start, system.old_scope), (0, None, None))
        system.kiosk_sways = lambda: [77]                   # the session's own sway, from before this end
        system.process_start = lambda pid: 150
        with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep'):
            self.assertFalse(system.late_end(lambda: calls.append('cover off')))
        self.assertNotIn('cover off', calls, 'the cover stays')
        self.assertNotIn(self.START, calls)

    def test_a_refused_kiosk_start_is_logged_and_asked_once_more(self):
        # refused twice: the end says no (end_failure not_started), so the report and the restart follow
        # (test_a_kiosk_refused_twice_is_reported_and_the_pc_restarts)
        for codes, want, said_want, ends in (
                ([0], 1, [], True),
                ([1, 0], 2, ['lock: the kiosk did not start (exit 1); asked once more'], True),
                ([1, 5], 2, ['lock: the kiosk did not start (exit 1); asked once more',
                             'lock: the kiosk did not start again either (exit 5)'], False),
                (['timeout', 0], 2, ['lock: the kiosk did not start (TimeoutExpired); asked once more'], True)):
            system, calls, _run = self.ended_system()
            codes, logged, slept = list(codes), [], []

            def run(command, **kw):
                calls.append(tuple(command))
                if command[:2] == ['systemctl', 'start']:
                    code = codes.pop(0)
                    if code == 'timeout':
                        raise lockd.subprocess.TimeoutExpired('systemctl', 30)
                    return mock.Mock(returncode=code)
                return mock.Mock(returncode=0)
            with mock.patch.object(lockd.subprocess, 'run', run), \
                    mock.patch.object(lockd.time, 'sleep', slept.append), \
                    mock.patch.object(lockd.tclock, 'log', logged.append):
                self.assertEqual(system.end_session('idle', before_restart=lambda: calls.append('cover off')), ends,
                                 codes)
            self.assertEqual(system.end_failure, None if ends else 'not_started')
            self.assertEqual(calls.count(self.START), want, codes)
            self.assertEqual(logged, said_want)
            self.assertEqual(slept.count(lockd.KIOSK_START_AGAIN_SECONDS), want - 1)

    def test_a_kiosk_refused_twice_is_reported_and_the_pc_restarts(self):
        system, calls, _run = self.ended_system()

        def run(command, **kw):
            calls.append(tuple(command))
            return mock.Mock(returncode=1 if command[:2] == ['systemctl', 'start'] else 0)
        with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep'), \
                mock.patch.object(lockd.tclock, 'log'):
            self.assertFalse(system.end_session('idle', before_restart=lambda: calls.append('cover off')))
            self.assertEqual(system.end_failure, 'not_started')
            self.assertEqual(calls.count(self.START), 2)
            # the last look: the kiosk has ended, so it is started once more; refused again: no, the PC restarts
            self.assertFalse(system.late_end(lambda: calls.append('cover off')))
            self.assertEqual(calls.count(self.START), 4)

    def test_a_kiosk_not_started_again_is_reported_with_its_reason(self):
        def not_started(reason, before_restart=None, stuck_seconds=None):
            self.system.end_failure = 'not_started'
            return False
        self.system.end_session = not_started
        self.system.order, whys = (), []
        self.system.report_stuck = lambda why=None: whys.append(why) or True
        self.system.idle = 60 * 60 + 60
        with mock.patch.object(lockd.tclock, 'log') as said:
            self.locker.tick()
        self.assertEqual(whys, ['not_started'])
        self.assertEqual(self.system.order, ('look', 'restart'))
        self.assertIn(mock.call('lock: the PC restarts: the kiosk was not started again'), said.call_args_list)

    def test_the_session_end_is_asked_with_tcwebs_own_limit_presence_and_status_with_a_short_one(self):
        with mock.patch.object(lockd.pwd, 'getpwnam', return_value=mock.Mock(pw_uid=1001, pw_gid=1001)), \
                mock.patch.object(lockd.tcwindow, 'Sway'), mock.patch.object(lockd.tcwindow, 'user_uid'):
            system = lockd.System()
        self.assertEqual(system.profile.timeout, lockd.PROFILE_ASK_SECONDS)
        self.assertEqual(system.profile_end.timeout, 60)
        self.assertEqual(system.profile.path, system.profile_end.path)
        asked = []
        system.profile = mock.Mock()
        system.profile.call.side_effect = AssertionError('the end is not asked with the short limit')
        system.profile_end = mock.Mock()
        system.profile_end.call.side_effect = lambda verb, args=None: asked.append(verb) or ({}, None)
        system.kiosk_state = lambda: ('inactive', 0)
        system.kiosk_left = lambda old_pid, whole=True: False
        system.boot_ticks = lambda: 200
        with mock.patch.object(lockd.subprocess, 'run', return_value=mock.Mock(returncode=0)):
            self.assertTrue(system.end_session('idle'))
        self.assertEqual(asked, ['end'])

    def test_a_profile_service_that_hangs_is_not_known_this_round(self):
        system = object.__new__(lockd.System)
        system.profile = mock.Mock()
        system.profile.call.side_effect = lockd.tcweb.Unanswered('not-running', 'the Browser did not answer', 503)
        self.assertEqual(system.presence(), {'signed_in': False, 'idle_seconds': 0})
        with self.assertRaises(lockd.CtlError):
            system.current()

    @unittest.skipIf(os.name == 'nt', 'a Unix socket')
    def test_tcweb_turns_no_answer_into_an_error_both_kinds_of_caller_catch(self):
        import socket
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'profile.sock')
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(2)
            try:
                client = lockd.tcweb.Client(path, timeout=0.3)
                with self.assertRaises(lockd.tcweb.Unanswered) as caught:      # connected, never answered
                    client.call('presence')
                self.assertIsInstance(caught.exception, OSError)
                self.assertIsInstance(caught.exception, lockd.CtlError)
                self.assertEqual((caught.exception.code, caught.exception.status), ('not-running', 503))
                with self.assertRaises(lockd.tcweb.Unanswered):                # the call's own limit
                    lockd.tcweb.Client(path).call('presence', timeout=0.3)
                accepted = [server.accept()[0] for _ in range(2)]
                for conn in accepted:
                    conn.close()
                # an answer that cannot be read (closed at once): a CtlError as before, not an OSError
                def close_at_once():
                    conn, _ = server.accept()
                    conn.recv(4096)
                    conn.close()
                helper = threading.Thread(target=close_at_once)
                helper.start()
                with self.assertRaises(lockd.CtlError) as caught:
                    client.call('presence')
                helper.join(5)
                self.assertNotIsInstance(caught.exception, OSError)
            finally:
                server.close()
        with self.assertRaises(lockd.CtlError) as caught:                      # not running: as before
            lockd.tcweb.Client(os.path.join(tmp, 'none.sock')).call('presence')
        self.assertNotIsInstance(caught.exception, OSError)

    def test_with_the_old_main_process_not_known_only_a_kiosk_of_new_sways_has_ended(self):
        system, _calls, _run = self.ended_system(states=(('active', 90),))
        system.end_began = 200
        starts = {80: 300, 81: 310, 82: 150}
        system.process_start = starts.get
        for sways, want in (([80, 81], True), ([80, 82], False), ([], False), ([0], False), ([83], False)):
            system.kiosk_sways = lambda sways=sways: sways
            with mock.patch.object(lockd.time, 'sleep'):
                self.assertEqual(system._kiosk_ended(0, lockd.time.monotonic(), 0), want, sways)
        system.kiosk_sways = lambda: [80]
        system.end_began = None
        self.assertFalse(system.only_new_sways(), 'when this end began not known')
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'uptime').write_text('12.50 3.00\n', encoding='ascii')
            with mock.patch.object(lockd, 'PROC', tmp), mock.patch.object(lockd.os, 'sysconf', lambda name: 100,
                                                                           create=True):
                self.assertEqual(lockd.System.boot_ticks(), 1250)
            with mock.patch.object(lockd, 'PROC', os.path.join(tmp, 'none')):
                self.assertIsNone(lockd.System.boot_ticks())

    def test_what_the_ended_session_left_is_killed_before_the_cover_goes(self):
        scope = '/user.slice/user-1001.slice/session-4.scope'
        with tempfile.TemporaryDirectory() as tmp:
            proc, cg = os.path.join(tmp, 'proc'), os.path.join(tmp, 'cg')
            os.makedirs(cg + scope)
            os.makedirs(os.path.join(proc, '70'))
            Path(proc, '70', 'comm').write_text('chromium\n', encoding='ascii')
            system = object.__new__(lockd.System)
            logged, ticks = [], iter(range(100000))
            with mock.patch.object(lockd, 'PROC', proc), mock.patch.object(lockd, 'CGROUP_ROOT', cg), \
                    mock.patch.object(lockd.time, 'sleep'), \
                    mock.patch.object(lockd.time, 'monotonic', lambda: next(ticks)), \
                    mock.patch.object(lockd.tclock, 'log', logged.append):
                Path(cg + scope, 'cgroup.procs').write_text('', encoding='ascii')
                system.old_scope = scope
                system.clear_scope()
                self.assertEqual(Path(cg + scope, 'cgroup.kill').read_text(encoding='ascii'), '1')
                self.assertEqual(logged, [])
                self.assertIsNone(system.old_scope, 'once')
                # something still there after the wait: its names logged, the end goes on (no restart for it)
                Path(cg + scope, 'cgroup.procs').write_text('70\n71\n', encoding='ascii')
                system.old_scope = scope
                system.clear_scope()
                self.assertEqual(logged, ['lock: still in the ended session after 5 s: ?, chromium'])
                # the scope gone already: nothing to do
                logged.clear()
                system.old_scope = scope + '-gone'
                system.clear_scope()
                system.old_scope = None
                system.clear_scope()
                self.assertEqual(logged, [])

    def test_a_kiosk_that_ended_by_the_last_look_gets_no_restart(self):
        self.system.end_session = lambda reason, before_restart=None, stuck_seconds=None: False
        self.system.late, self.system.order = True, ()
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        self.assertEqual(self.system.order, ('report', 'look'), 'no restart')
        self.assertFalse(self.locker.stuck)
        self.assertFalse(self.locker.covering, 'the cover off: the session ends as usual')
        self.assertIsNotNone(self.locker.end_done)

    def test_a_failure_in_a_step_of_the_end_does_not_keep_the_end_from_coming(self):
        def broken(proc, cdp):
            raise RuntimeError('the browser cannot be stopped')
        self.system.stop_browser = broken
        self.system.idle = 60 * 60 + 60
        with mock.patch.object(lockd.tclock, 'log') as said:
            self.locker.tick()
        self.assertEqual(self.system.ended, ['idle'], 'the end came all the same')
        self.assertIn(mock.call('lock: ending the lock browser failed (RuntimeError); the session ends all the same'),
                      said.call_args_list)

    def test_no_thread_for_the_end_restarts_the_pc_with_the_cover_on(self):
        def no_thread(call):
            raise RuntimeError("can't start new thread")
        self.locker.spawn = no_thread
        self.system.order = ()
        self.system.idle = 60 * 60 + 60
        with mock.patch.object(lockd.tclock, 'log'):
            self.locker.tick()
        self.assertEqual(self.system.order, ('report', 'restart'))
        self.assertTrue(self.locker.stuck)
        self.assertTrue(self.locker.covering)

    def test_a_report_that_fails_goes_on_to_the_restart(self):
        self.system.end_session = lambda reason, before_restart=None, stuck_seconds=None: False
        self.system.order = ()

        def broken():
            self.system.order = tuple(self.system.order) + ('report',)
            raise OSError('no socket')
        self.system.report_stuck = broken
        self.system.idle = 60 * 60 + 60
        with mock.patch.object(lockd.tclock, 'log') as said:
            self.locker.tick()
        self.assertEqual(self.system.order, ('report', 'look', 'restart'))
        self.assertIn(mock.call('lock: the fault report failed (OSError)'), said.call_args_list)

    def test_a_failure_in_the_end_goes_on_to_the_restart(self):
        def broken(reason, before_restart=None, stuck_seconds=None):
            raise OSError('systemctl cannot start')
        self.system.end_session = broken
        self.system.order = ()
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        self.assertEqual(self.system.order, ('report', 'look', 'restart'))
        self.assertTrue(self.locker.stuck)
        self.assertTrue(self.locker.covering)

    def test_a_stuck_end_is_reported_then_the_pc_restarts_with_the_cover_on(self):
        self.system.end_session = lambda reason, before_restart=None, stuck_seconds=None: (
            self.system.ended.append(stuck_seconds) and False)
        self.system.order = ()
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        self.assertEqual(self.system.ended, [300], 'lock.stuck_restart_seconds is handed to the end')
        self.assertEqual(self.system.order, ('report', 'look', 'restart'),
                         'the report first, one more look at the kiosk, then the restart')
        self.assertTrue(self.locker.stuck)
        self.assertTrue(self.locker.covering, 'covered until the restart')
        self.locker.tick()
        self.assertEqual(self.system.order, ('report', 'look', 'restart'), 'once')

    def test_a_late_end_gets_no_report_and_no_restart(self):
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        self.assertEqual(self.system.ended, ['idle'])
        self.assertEqual((self.system.reports, self.system.restarts), (0, 0))
        self.assertFalse(self.locker.stuck)

    def test_the_restart_is_asked_then_forced_if_this_service_still_runs(self):
        system = object.__new__(lockd.System)
        system.unrepeatable_write = lambda: False
        for code, want in ((0, [('systemctl', '--no-block', 'reboot'), ('sleep', 180),
                                ('systemctl', 'reboot', '--force'), ('sleep', 60),
                                ('systemctl', 'reboot', '--force', '--force')]),
                           (1, [('systemctl', '--no-block', 'reboot'), ('systemctl', 'reboot', '--force'),
                                ('systemctl', 'reboot', '--force', '--force')])):
            calls = []

            def run(command, **kw):
                if command[:2] == ['systemctl', 'is-system-running']:
                    return mock.Mock(returncode=0, stdout='running\n')
                calls.append(tuple(command))
                return mock.Mock(returncode=code)
            with mock.patch.object(lockd.subprocess, 'run', run), \
                    mock.patch.object(lockd.time, 'sleep', lambda s: calls.append(('sleep', s))), \
                    mock.patch.object(lockd.tclock, 'log'):
                system.restart_pc()
            self.assertEqual(calls, want, code)

    def going_down_run(self, states, jobs, code=0):
        """A systemctl that says `states` in turn to is-system-running (the last one stays), `jobs` to list-jobs and
        `code` to everything else; (run, calls)."""
        calls, states = [], list(states)

        def run(command, **kw):
            if command[:2] == ['systemctl', 'is-system-running']:
                return mock.Mock(returncode=0, stdout=(states.pop(0) if len(states) > 1 else states[0]) + '\n')
            if command[:2] == ['systemctl', 'list-jobs']:
                return mock.Mock(returncode=0, stdout=jobs)
            calls.append(tuple(command))
            return mock.Mock(returncode=code)
        return run, calls

    def test_a_switch_off_never_becomes_a_restart(self):
        # second reading, 1 January 2027: while the PC goes down, no restart is asked; a kiosk that holds a Switch off
        # up gets the power forced off after the wait, never a reboot
        system = object.__new__(lockd.System)
        system.unrepeatable_write = lambda: False
        power_off = [('sleep', 180), ('systemctl', 'poweroff', '--force'), ('sleep', 60),
                     ('systemctl', 'poweroff', '--force', '--force')]
        for jobs, want in (('7 poweroff.target start running\n12 thinclient-kiosk.service stop running\n', power_off),
                           ('', power_off),                                              # not known: power off
                           ('7 reboot.target start running\n', [('sleep', 180), ('systemctl', 'reboot', '--force'),
                                                                ('sleep', 60),
                                                                ('systemctl', 'reboot', '--force', '--force')])):
            run, calls = self.going_down_run(['stopping'], jobs)
            with mock.patch.object(lockd.subprocess, 'run', run), \
                    mock.patch.object(lockd.time, 'sleep', lambda s: calls.append(('sleep', s))), \
                    mock.patch.object(lockd.tclock, 'log') as said:
                system.restart_pc()
            self.assertEqual(calls, want, jobs)
            self.assertNotIn(('systemctl', '--no-block', 'reboot'), calls, 'no restart is asked')
        self.assertIn(mock.call('lock: the PC has not restarted 60 s after the forced step; at once'),
                      said.call_args_list)
        # our restart refused because a Switch off came meanwhile: the power is forced off
        run, calls = self.going_down_run(['running', 'stopping'], '7 poweroff.target start running\n', code=1)
        with mock.patch.object(lockd.subprocess, 'run', run), \
                mock.patch.object(lockd.time, 'sleep', lambda s: calls.append(('sleep', s))), \
                mock.patch.object(lockd.tclock, 'log'):
            system.restart_pc()
        self.assertEqual(calls, [('systemctl', '--no-block', 'reboot'), ('systemctl', 'poweroff', '--force'),
                                 ('systemctl', 'poweroff', '--force', '--force')])
        # our own restart under way (a reboot.target job): forced as a restart
        run, calls = self.going_down_run(['running', 'stopping'], '9 reboot.target start running\n')
        with mock.patch.object(lockd.subprocess, 'run', run), \
                mock.patch.object(lockd.time, 'sleep', lambda s: calls.append(('sleep', s))), \
                mock.patch.object(lockd.tclock, 'log'):
            system.restart_pc()
        self.assertEqual(calls[:3], [('systemctl', '--no-block', 'reboot'), ('sleep', 180),
                                     ('systemctl', 'reboot', '--force')])

    def test_what_the_pc_is_going_down_for(self):
        system = object.__new__(lockd.System)
        for jobs, code, want in (('7 poweroff.target start running\n', 0, 'poweroff'),
                                 ('7 halt.target start running\n', 0, 'poweroff'),
                                 ('7 reboot.target start running\n', 0, 'reboot'),
                                 ('7 reboot.target start running\n8 poweroff.target start waiting\n', 0, 'poweroff'),
                                 ('12 thinclient-kiosk.service stop running\n', 0, 'unknown'),
                                 ('', 0, 'unknown'), ('7 reboot.target start running\n', 1, 'unknown')):
            def run(command, **kw):
                if command[:2] == ['systemctl', 'is-system-running']:
                    return mock.Mock(returncode=0, stdout='stopping\n')
                return mock.Mock(returncode=code, stdout=jobs)
            with mock.patch.object(lockd.subprocess, 'run', run):
                self.assertEqual(system.going_down(), want, jobs)

        def broken(command, **kw):
            if command[:2] == ['systemctl', 'is-system-running']:
                return mock.Mock(returncode=0, stdout='stopping\n')
            raise OSError('no answer')
        with mock.patch.object(lockd.subprocess, 'run', broken):
            self.assertEqual(system.going_down(), 'unknown')

    def restart_with(self, answers):
        """restart_pc with going_down answering `answers` in turn (the last one stays) and systemctl `0` otherwise;
        the commands and sleeps."""
        system = object.__new__(lockd.System)
        system.unrepeatable_write = lambda: False
        answers, calls = list(answers), []
        system.going_down = lambda: answers.pop(0) if len(answers) > 1 else answers[0]

        def run(command, **kw):
            calls.append(tuple(command))
            return mock.Mock(returncode=0 if command[:3] != ['systemctl', '--no-block', 'reboot'] else self.ask_code)
        with mock.patch.object(lockd.subprocess, 'run', run), \
                mock.patch.object(lockd.time, 'sleep', lambda s: calls.append(('sleep', s))), \
                mock.patch.object(lockd.tclock, 'log'):
            system.restart_pc()
        return [c for c in calls if c[0] == 'sleep' or '--force' in c or 'reboot' in c]

    def test_a_reason_not_known_while_going_down(self):
        # second reading, 1 January 2027: an update's restart hanging while list-jobs says nothing must not end as a
        # PC switched off; our own accepted restart is a restart; else list-jobs once more after the wait, then off
        self.ask_code = 0
        self.assertEqual(self.restart_with([None, 'unknown'])[:3], [('systemctl', '--no-block', 'reboot'),
                                                                   ('sleep', 180), ('systemctl', 'reboot', '--force')])
        # already going down, not known: after the wait asked again
        self.assertEqual(self.restart_with(['unknown', 'reboot'])[:2],
                         [('sleep', 180), ('systemctl', 'reboot', '--force')])
        self.assertEqual(self.restart_with(['unknown', 'unknown'])[:2],
                         [('sleep', 180), ('systemctl', 'poweroff', '--force')])
        # our restart refused while going down for a reason not known: the wait, asked again
        self.ask_code = 1
        self.assertEqual(self.restart_with([None, 'unknown', 'reboot'])[:3],
                         [('systemctl', '--no-block', 'reboot'), ('sleep', 180), ('systemctl', 'reboot', '--force')])
        self.assertEqual(self.restart_with([None, 'unknown', 'unknown'])[:3],
                         [('systemctl', '--no-block', 'reboot'), ('sleep', 180), ('systemctl', 'poweroff', '--force')])

    def test_an_install_being_written_is_waited_for_before_anything_is_forced(self):
        system = object.__new__(lockd.System)
        looks, now, logged = [True, True, False], [0.0], []
        system.unrepeatable_write = lambda: looks.pop(0) if len(looks) > 1 else looks[0]

        def sleep(seconds):
            now[0] += seconds
        with mock.patch.object(lockd.time, 'sleep', sleep), \
                mock.patch.object(lockd.time, 'monotonic', lambda: now[0]), \
                mock.patch.object(lockd.tclock, 'log', logged.append):
            system.hold_for_writes()
            self.assertEqual(now[0], 10, 'looked at every 5 s until it was written')
            self.assertEqual(logged, ['lock: an install is being written; the forced step waits for it, at most 600 s',
                                      'lock: the install was written; the forced step goes on'])
            self.assertEqual(system.write_wait_left, 590)
            # one that never ends: the rest of the 10 minutes, then the forced step goes on; then no more waiting
            looks[:] = [True]
            system.hold_for_writes()
            self.assertEqual(now[0], 600)
            self.assertEqual(logged[-1],
                             'lock: the install is still being written after 590 s; the forced step goes on')
            system.hold_for_writes()
            self.assertEqual(now[0], 600, 'the 10 minutes are for the whole restart')
        # the order: the wait comes before the forced steps
        system = object.__new__(lockd.System)
        order = []
        system.going_down = lambda: 'poweroff'
        system.hold_for_writes = lambda: order.append('hold')

        def run(command, **kw):
            order.append(tuple(command))
            return mock.Mock(returncode=0)
        with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep'), \
                mock.patch.object(lockd.tclock, 'log'):
            system.restart_pc()
        self.assertEqual(order, ['hold', ('systemctl', 'poweroff', '--force'), 'hold',
                                 ('systemctl', 'poweroff', '--force', '--force')])

    def test_only_a_write_with_no_second_copy_holds_the_forced_step(self):
        system = object.__new__(lockd.System)
        for reason, unrepeatable, want in (('busy', True, True), ('busy', False, False), ('kept-on', True, True),
                                           ('kept-on', False, False), (None, True, False)):
            with mock.patch.object(lockd.tcpower, 'busy_reason', return_value=reason), \
                    mock.patch.object(lockd.tcpower, 'no_second_copy', return_value=unrepeatable):
                self.assertEqual(system.unrepeatable_write(), want, (reason, unrepeatable))
        with mock.patch.object(lockd.tcpower, 'busy_reason', side_effect=RuntimeError('broken')):
            self.assertTrue(system.unrepeatable_write(), 'not known: waited for')
        self.assertEqual(lockd.tcpower.NO_SECOND_COPY_UNITS,
                         ('thinclient-stick-install.service', 'thinclient-install.service'))
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, '9'))
            Path(tmp, '9', 'cmdline').write_bytes(b'/usr/local/sbin/thinclient-stick\0update\0')
            self.assertFalse(lockd.tcpower.no_second_copy(lambda units: False, tmp), 'an update has its second copy')
            self.assertTrue(lockd.tcpower.no_second_copy(lambda units: 'thinclient-install.service' in units, tmp))
            Path(tmp, '9', 'cmdline').write_bytes(b'python3\0/usr/local/sbin/thinclient-erase-install\0')
            self.assertTrue(lockd.tcpower.no_second_copy(lambda units: False, tmp))
            # thinclient-stick: only its `install` (the install drive); its updates and boot files have a second copy
            for cmdline, want in ((b'/usr/bin/python3\0/usr/local/sbin/thinclient-stick\0install\0', True),
                                  (b'/usr/bin/python3\0-I\0/usr/local/sbin/thinclient-stick\0install\0', True),
                                  (b'/usr/local/sbin/thinclient-stick\0install\0', True),
                                  (b'/usr/bin/python3\0/usr/local/sbin/thinclient-stick\0update\0', False),
                                  (b'/usr/bin/python3\0/usr/local/sbin/thinclient-stick\0boot\0', False),
                                  (b'/usr/bin/python3\0/usr/local/sbin/thinclient-stick\0good\0install\0', False)):
                Path(tmp, '9', 'cmdline').write_bytes(cmdline)
                self.assertEqual(lockd.tcpower.no_second_copy(lambda units: False, tmp), want, cmdline)

    def test_a_oneshot_unit_at_its_work_holds_the_forced_step(self):
        # second reading, 1 January 2027: thinclient-stick-install.service is a oneshot, "activating" while it works
        # (is-active says no then): its ActiveState is read
        system = object.__new__(lockd.System)
        with tempfile.TemporaryDirectory() as tmp:
            proc = os.path.join(tmp, 'proc')
            os.makedirs(proc)                                   # no program of any write runs
            for states, want in (({'thinclient-stick-install.service': 'activating'}, True),
                                 ({'thinclient-install.service': 'activating'}, True),
                                 ({'thinclient-install.service': 'active'}, True),
                                 ({'thinclient-stick-install.service': 'deactivating'}, True),
                                 ({'thinclient-stick-update.service': 'activating'}, False),    # an update: no wait
                                 ({}, False)):
                def run(command, **kw):
                    self.assertEqual(command[:5], ['systemctl', 'show', '-p', 'ActiveState', '--value'])
                    return mock.Mock(returncode=0, stdout=''.join(states.get(u, 'inactive') + '\n'
                                                                  for u in command[5:]))
                with mock.patch.object(lockd, 'PROC', proc), mock.patch.object(lockd.subprocess, 'run', run), \
                        mock.patch.object(lockd.tcpower, 'BUILDVM_ON_FILE', os.path.join(tmp, 'no-mark')):
                    self.assertEqual(system.unrepeatable_write(), want, states)
            # the program alone (its unit not known to be at work): the wait comes too
            os.makedirs(os.path.join(proc, '9'))
            Path(proc, '9', 'cmdline').write_bytes(b'/usr/bin/python3\0/usr/local/sbin/thinclient-stick\0install\0')
            idle = mock.Mock(returncode=0, stdout='inactive\n')
            with mock.patch.object(lockd, 'PROC', proc), \
                    mock.patch.object(lockd.subprocess, 'run', return_value=idle), \
                    mock.patch.object(lockd.tcpower, 'BUILDVM_ON_FILE', os.path.join(tmp, 'no-mark')):
                self.assertTrue(system.unrepeatable_write())
                Path(proc, '9', 'cmdline').write_bytes(b'/usr/bin/python3\0/usr/local/sbin/thinclient-stick\0update\0')
                self.assertFalse(system.unrepeatable_write(), 'an update has its second copy: no wait')

    def test_no_second_kiosk_start_while_the_pc_goes_down(self):
        system = object.__new__(lockd.System)
        run, calls = self.going_down_run(['stopping'], '7 poweroff.target start running\n', code=1)
        logged = []
        with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep'), \
                mock.patch.object(lockd.tclock, 'log', logged.append):
            self.assertTrue(system.start_kiosk(), 'nothing more: no report, no restart')
        self.assertEqual(calls, [self.START])
        self.assertEqual(logged, ['lock: the kiosk did not start (exit 1); the PC is going down, nothing more'])
        run, calls = self.going_down_run(['running'], '', code=1)
        with mock.patch.object(lockd.subprocess, 'run', run), mock.patch.object(lockd.time, 'sleep'), \
                mock.patch.object(lockd.tclock, 'log'):
            self.assertFalse(system.start_kiosk())
        self.assertEqual(calls, [self.START, self.START])
        system.going_down = lambda: None
        with mock.patch.object(lockd.subprocess, 'run', side_effect=OSError('no systemctl')):
            self.assertIsNone(lockd.System.going_down(system))

    @unittest.skipIf(os.name == 'nt', 'a Unix socket')
    def test_the_report_asks_thinclient_faults_and_reads_its_one_byte(self):
        import socket
        system = object.__new__(lockd.System)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'faults.sock')
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(2)
            heard = []

            def serve(answers):
                for answer in answers:
                    conn, _ = server.accept()
                    with conn:
                        heard.append(conn.recv(100))
                        conn.sendall(answer)
            worker = threading.Thread(target=serve, args=([b'1', b'0'],), daemon=True)
            worker.start()
            self.assertTrue(system.report_stuck(path=path, seconds=5))
            self.assertFalse(system.report_stuck(path=path, seconds=5))
            worker.join(5)
            server.close()
            self.assertEqual(heard, [b'{"what": "stuck"}\n'] * 2)
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            os.unlink(path)
            server.bind(path)
            server.listen(1)
            heard.clear()
            worker = threading.Thread(target=serve, args=([b'1'],), daemon=True)
            worker.start()
            self.assertTrue(system.report_stuck('not_started', path=path, seconds=5))
            worker.join(5)
            server.close()
            self.assertEqual(heard, [b'{"what": "stuck", "why": "not_started"}\n'])
            self.assertFalse(system.report_stuck(path=path, seconds=1), 'nobody there: no, and no wait')

    def test_no_answer_from_systemd_reads_as_unknown(self):
        system = object.__new__(lockd.System)
        with mock.patch.object(lockd.subprocess, 'run', side_effect=OSError):
            self.assertEqual(system.kiosk_state(), ('', 0))

    def test_the_lock_service_is_last_for_the_out_of_memory_killer(self):
        unit = (RFS / 'etc/systemd/system/thinclient-lock.service').read_text()
        self.assertIn('\nOOMScoreAdjust=-900\n', unit)

    def test_the_lock_window_may_take_90_seconds(self):
        self.assertEqual(lockd.WINDOW_WAIT, 90)

    def test_idle_with_nobody_signed_in_does_nothing(self):
        self.system.signed_in, self.system.cur, self.system.idle = False, None, 10 * 3600
        self.locker.tick()
        self.assertFalse(self.locker.locked)
        self.assertEqual(self.system.ended, [])

    def test_the_session_ended_elsewhere_ends_it_here_then_lets_go(self):
        self.locked_with_window()
        self.system.cur = None
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'])        # through the session's end, never an unlock
        self.assertEqual(self.system.stopped, 1)
        self.assertTrue(self.locker.locked)
        self.now[0] += lockd.ENDING_SECONDS + 1
        self.locker.tick()
        self.assertFalse(self.locker.locked)
        self.assertIsNone(tclock.locked_pid(self.state))
        self.assertEqual(self.system.sway_cmds[-1], 'mode default')
        self.assertNotIn('mode default; workspace desk', self.system.sway_cmds)

    def test_another_session_open_ends_the_locked_one(self):
        self.system.cur = {'session_id': 's1', 'user': 'asha@example.org', 'profile': 'work'}
        self.locked_with_window()
        self.system.cur = {'session_id': 's2', 'user': 'ravi@example.org', 'profile': 'work'}
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'])
        self.system.cur = {'session_id': 's3', 'user': 'ravi@example.org', 'profile': 'work'}   # someone signed in
        self.now[0] += lockd.ENDING_SECONDS + 1
        self.locker.tick()
        self.assertFalse(self.locker.locked)
        self.assertIsNone(tclock.locked_pid(self.state))

    def test_no_answer_about_the_session_keeps_it_locked(self):
        # review, 22 December 2026: thinclient-profile-ctl not answering is not "no session"
        self.locked_with_window()
        self.system.cur = 'no answer'
        for _ in range(3):
            self.now[0] += 5
            self.locker.tick()
        self.assertTrue(self.locker.locked)
        self.assertEqual(tclock.locked_pid(self.state), 4242)
        self.assertEqual(self.system.ended, [])
        self.assertEqual(self.system.stopped, 0)
        self.assertNotIn('mode default', ' '.join(self.system.sway_cmds))
        self.system.proc.code = 0                   # the lock window still ending ends the session
        self.locker.tick()
        self.assertEqual(self.system.ended, ['unknown'])
        self.system.cur = 'no answer'
        self.now[0] += lockd.ENDING_SECONDS + 1
        self.locker.tick()
        self.assertTrue(self.locker.locked, 'after the end, still no answer: the lock stays')
        self.system.cur = None
        self.locker.tick()
        self.assertFalse(self.locker.locked)

    def test_no_answer_while_unlocked_locks_nothing_and_ends_nothing(self):
        self.system.cur, self.system.idle = 'no answer', 15 * 60
        self.locker.tick()
        self.assertFalse(self.locker.locked)
        self.assertEqual(self.locker.now(), {'locked': False, 'known': False})   # P198: not known, not "nobody"
        self.assertEqual(self.system.ended, [])

    def test_cookies_go_whenever_the_lock_page_shows_again(self):
        # review, 22 December 2026: the timeout and "left the sign-in service" paths kept them before
        self.locked_with_window()
        self.system.cdp.page('T1', SIGNIN)
        self.locker.tick()
        self.system.cdp.sent.clear()
        self.now[0] += 121
        self.locker.tick()                          # not finished in time
        methods = [m for m, _ in self.system.cdp.sent]
        self.assertIn('Storage.clearCookies', methods)
        self.assertLess(methods.index('Storage.clearCookies'), methods.index('Target.createTarget'))
        self.system.cdp.sent.clear()
        self.system.cdp.page('T101', 'https://elsewhere.example.net/')
        self.locker.tick()                          # left the sign-in service
        methods = [m for m, _ in self.system.cdp.sent]
        self.assertLess(methods.index('Storage.clearCookies'), methods.index('Target.createTarget'))

    def test_the_account_is_noted_at_the_first_unlock_and_must_match_later(self):
        self.system.cur = {'session_id': 's1', 'user': 'asha@example.org', 'profile': 'work'}
        self.locked_with_window()
        self.system.me = {'user': {'pk': 7, 'email': 'asha@example.org'}, 'original': None}
        self.system.cdp.page('T1', 'https://sso.example.org/api/v3/core/users/me/')
        self.locker.tick()
        self.assertFalse(self.locker.locked)
        self.assertEqual(self.locker.accounts, {'s1': 7})
        self.system.cdp = FakeCdp()
        self.system.started_urls.clear()
        self.locked_with_window()
        self.system.me = {'user': {'pk': 8, 'email': 'asha@example.org'}, 'original': None}   # another account
        self.system.cdp.page('T1', 'https://sso.example.org/api/v3/core/users/me/')
        self.locker.tick()
        self.assertTrue(self.locker.locked)
        create = [p for m, p in self.system.cdp.sent if m == 'Target.createTarget'][-1]
        self.assertIn('Only%20Asha%20can%20unlock%20this%20screen.', create['url'])

    def test_an_administrator_acting_as_the_person_never_unlocks(self):
        self.locked_with_window()
        self.system.me = {'user': {'pk': 7, 'email': 'asha@example.org'}, 'original': {'pk': 1, 'username': 'admin'}}
        self.system.cdp.page('T1', 'https://sso.example.org/api/v3/core/users/me/')
        self.locker.tick()
        self.assertTrue(self.locker.locked)

    def test_the_lock_browser_starts_without_extensions(self):
        words = ['--kiosk', '--disable-features=Translate,MediaRouter,DisableLoadExtensionCommandLineSwitch',
                 '--load-extension=/usr/share/thinclient/consent-extension', '--disable-extensions-except=/x',
                 '--class=thinclient-desk', '--app=https://x', '--user-data-dir=/home/kiosk/p', '--ozone-platform=wayland']
        self.assertEqual(lockd.lock_flags(words),
                         ['--kiosk', '--disable-features=Translate,MediaRouter,DisableLoadExtensionCommandLineSwitch',
                          '--ozone-platform=wayland'])
        source = (RFS / 'usr/local/sbin/thinclient-lock').read_text(encoding='utf-8')
        self.assertIn("'--no-first-run', '--disable-extensions', url]", source)

    def test_the_real_current_tells_no_answer_from_no_session(self):
        class Profile:
            def __init__(self, answer):
                self.answer = answer

            def call(self, verb, args=None):
                if isinstance(self.answer, Exception):
                    raise self.answer
                return self.answer, None
        system = lockd.System.__new__(lockd.System)
        system.profile = Profile(lockd.CtlError('failed', 'down', 502))
        with self.assertRaises(lockd.CtlError):
            system.current()
        system.profile = Profile({'available': True})
        with self.assertRaises(lockd.CtlError):
            system.current()
        system.profile = Profile({'current': None})
        self.assertIsNone(system.current())
        system.profile = Profile({'current': {'session_id': 's1', 'profile': 'work', 'user': 'a@b.c'}})
        self.assertEqual(system.current()['session_id'], 's1')

    def test_names_only_for_an_email_user(self):
        with self.assertRaises(lockd.CtlError):
            self.locker.set_name('Administrator', 'X')
        self.locker.set_name('Asha@example.org', 'Asha Rao')
        self.assertEqual(self.locker.names, {'asha@example.org': 'Asha Rao'})

    def test_without_a_name_the_email_gives_it(self):
        self.locker.now()
        self.assertIn('Locked.%20Asha%20is%20signed%20in.', self.system.started_urls[0])


class EndingTest(unittest.TestCase):
    """The session's end runs without the lock held (review of run B, 31 December 2026: status and the menu's Lock
    waited up to the kiosk's stop limit, and the menu's call timed out)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, 'locked')
        self.now = [1000.0]
        self.system = FakeSystem()
        self.release, self.inside = threading.Event(), threading.Event()
        plain = self.system.end_session

        def slow_end(reason, before_restart=None, **kw):      # the kiosk's stop takes its time
            self.inside.set()
            self.release.wait(10)
            return plain(reason, before_restart, **kw)
        self.system.end_session = slow_end
        self.threads = []

        def spawn(call):
            t = threading.Thread(target=call, daemon=True)
            self.threads.append(t)
            t.start()
        self.locker = lockd.Locker(self.system, clock=lambda: self.now[0], settings=lambda: dict(tclock.DEFAULTS),
                                   state=self.state, spawn=spawn)

    def tearDown(self):
        self.release.set()
        for t in self.threads:
            t.join(5)
        self.tmp.cleanup()

    def timed(self, call):
        got, t = [], threading.Thread(target=lambda: got.append(call()), daemon=True)
        t.start()
        t.join(2)
        self.assertFalse(t.is_alive(), 'it waited for the session\'s end')
        return got[0]

    def test_status_and_lock_are_answered_while_the_session_ends_and_nothing_is_carried_over(self):
        self.system.idle = 60 * 60 + 60                 # past the session's idle end: the end begins
        self.locker.tick()
        self.assertTrue(self.inside.wait(2))
        self.assertEqual(self.timed(self.locker.status), {'locked': True, 'unlocking': False, 'ending': True})
        self.assertEqual(self.timed(self.locker.now), {'locked': True})     # answered at once, nothing kept
        self.timed(self.locker.tick)                    # a round meanwhile does not wait either
        self.assertEqual(self.system.ended, [])
        self.release.set()
        for t in self.threads:
            t.join(5)
        self.assertEqual(self.system.ended, ['idle'])
        # the next person signs in on the kiosk that started again: a new session, not idle
        self.system.cur, self.system.signed_in, self.system.idle = (
            {'user': 'ravi@example.org', 'profile': 'work', 'session_id': 'n' * 32}, True, 0)
        self.now[0] += lockd.ENDING_SECONDS + 1
        self.locker.tick()                              # the end is over: the lock is let go
        self.assertFalse(self.locker.locked)
        before = len(self.system.started_urls)
        self.locker.tick()
        self.assertFalse(self.locker.locked)            # the Lock asked during the end did not come back
        self.assertEqual(len(self.system.started_urls), before)
        self.assertEqual(self.locker.status(), {'locked': False, 'unlocking': False, 'ending': False})

    def test_the_wait_after_the_end_counts_from_when_it_came_back(self):
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        self.assertTrue(self.inside.wait(2))
        self.now[0] += 200                              # the kiosk's stop took long
        self.release.set()
        for t in self.threads:
            t.join(5)
        self.system.cur = None
        self.locker.tick()
        self.assertTrue(self.locker.locked)             # still kept a little while, so the kiosk's start is seen
        self.now[0] += lockd.ENDING_SECONDS + 1
        self.locker.tick()
        self.assertFalse(self.locker.locked)

    def test_an_end_that_finds_the_kiosk_still_running_keeps_it_covered(self):
        self.system.end_session = lambda reason, before_restart=None, **kw: False
        self.system.idle = 60 * 60 + 60
        self.locker.tick()
        for t in self.threads:
            t.join(5)
        self.assertTrue(self.locker.stuck)
        self.now[0] += lockd.ENDING_SECONDS + 1
        self.locker.tick()
        self.assertTrue(self.locker.locked)


class HandlerTest(unittest.TestCase):
    def test_a_caller_that_hung_up_gives_one_line_not_a_traceback(self):
        class Gone:
            def sendall(self, data):
                raise BrokenPipeError(32, 'Broken pipe')
        handler = lockd.make_handler(None, 1000).__new__(lockd.make_handler(None, 1000))
        handler.request = Gone()
        said = []
        with mock.patch.object(tclock, 'log', said.append):
            handler.reply({'ok': True})
        self.assertEqual(said, ['lock: the answer could not be sent (BrokenPipeError)'])


class ConsentHostTest(unittest.TestCase):
    def test_the_desk_name_goes_to_the_lock(self):
        calls = []
        self.assertTrue(consent.lock_name({'name': 'Asha Rao', 'user': 'asha@example.org'},
                                          lambda verb, args: calls.append((verb, args))))
        self.assertEqual(calls, [('name', {'user': 'asha@example.org', 'name': 'Asha Rao'})])
        self.assertFalse(consent.lock_name({'name': '', 'user': 'a@b.c'}, lambda *a: None))
        self.assertFalse(consent.lock_name({'name': 5, 'user': 'a@b.c'}, lambda *a: None))

    def test_lock_from_the_persons_menu(self):
        # P198 (agreed with the Desk's team, 25 December 2026): {"type": "lock"} -> {"type": "lock", "ok": ...}
        asked = []
        self.assertEqual(consent.lock_answer(lambda verb, args: asked.append((verb, args)) or {'locked': True}),
                         {'type': 'lock', 'ok': True})
        self.assertEqual(asked, [('now', {})], 'what Win+L does')
        self.assertEqual(consent.lock_answer(lambda v, a: {'locked': False}),
                         {'type': 'lock', 'ok': False, 'error': 'not-signed-in'})
        self.assertEqual(consent.lock_answer(lambda v, a: {'locked': False, 'known': False}),
                         {'type': 'lock', 'ok': False, 'error': 'failed'})

        def down(verb, args):
            raise lockd.CtlError('unavailable', 'the lock service is not running', 503)
        for call in (down, lambda v, a: None):
            self.assertEqual(consent.lock_answer(call), {'type': 'lock', 'ok': False, 'error': 'failed'})

    def test_lock_through_the_real_service_end_to_end(self):
        system = FakeSystem()
        locker = lockd.Locker(system, clock=lambda: 1000.0, settings=lambda: dict(tclock.DEFAULTS),
                              state=os.path.join(tempfile.mkdtemp(), 'locked'))
        self.assertEqual(consent.lock_answer(lambda verb, args: locker.now()), {'type': 'lock', 'ok': True})
        system2 = FakeSystem()
        system2.cur = None
        locker2 = lockd.Locker(system2, clock=lambda: 1000.0, settings=lambda: dict(tclock.DEFAULTS),
                               state=os.path.join(tempfile.mkdtemp(), 'locked'))
        self.assertEqual(consent.lock_answer(lambda verb, args: locker2.now())['error'], 'not-signed-in')


class SettingsTest(unittest.TestCase):
    def test_defaults_and_ranges(self):
        s = tcsettings.check({})
        self.assertEqual(s['lock'], {'idle_minutes': 15, 'unlock_seconds': 120, 'stuck_restart_seconds': 300})
        self.assertEqual(tcsettings.LIMITS['lock.stuck_restart_seconds'], (60, 3600))
        self.assertEqual(tclock.LIMITS['stuck_restart_seconds'], (60, 3600))
        self.assertEqual(s['web']['idle_minutes'], 60)
        self.assertEqual(tcsettings.LIMITS['web.idle_minutes'], (5, 240))
        for bad in ({'idle_minutes': 0}, {'idle_minutes': 121}, {'unlock_seconds': 29}, {'unlock_seconds': 601},
                    {'idle_minutes': True}, {'stuck_restart_seconds': 59},
                    {'stuck_restart_seconds': 3601}, {'stuck_restart_seconds': 300.0}):
            with self.assertRaises(tcsettings.SettingsError):
                tcsettings.check({'lock': bad})
        with self.assertRaises(tcsettings.SettingsError):
            tcsettings.check({'lock': {'nope': 1}})

    def test_the_retired_phone_unlock_still_passes_and_is_not_used(self):
        # P422: a signed file, a PC's kept copy or a profile written while lock.phone_unlock existed (Decision 2,
        # 22 December 2026) still passes; the one switch is phone_signin.unlock
        for value in (True, False, 'yes'):
            out = tcsettings.check({'lock': {'phone_unlock': value, 'idle_minutes': 10}})
            self.assertNotIn('phone_unlock', out['lock'])
            self.assertEqual(out['lock']['idle_minutes'], 10)
            self.assertIs(out['phone_signin']['unlock'], False)
            profile = tc.merged({'lock': {'phone_unlock': value}})
            self.assertNotIn('phone_unlock', profile['lock'])
        text, _group = tcsettings.files(tcsettings.check({'lock': {'phone_unlock': True}}))['etc/thinclient/lock.json']
        self.assertNotIn('phone_unlock', text)

    def test_the_lock_file(self):
        s = tcsettings.check({'lock': {'idle_minutes': 10}, 'web': {'idle_minutes': 90}})
        text, group = tcsettings.files(s)['etc/thinclient/lock.json']
        self.assertEqual(group, 'lock')
        data = json.loads(text)
        self.assertEqual(data, {'idle_minutes': 10, 'unlock_seconds': 120, 'stuck_restart_seconds': 300,
                                'session_minutes': 90, 'save_seconds': 60})
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'lock.json')
            Path(path).write_text(text, encoding='utf-8')
            self.assertEqual(tclock.settings(path)['session_minutes'], 90)
            Path(path).write_text('{"idle_minutes": 999, "phone_unlock": 1}', encoding='utf-8')
            self.assertEqual(tclock.settings(path), tclock.DEFAULTS)

    def test_left_out_of_the_signed_file_at_its_defaults(self):
        profile = tc.merged({})
        out = tc.leave_out_defaults(tcsettings.check(tc.operational(profile)))
        self.assertNotIn('lock', out)
        profile['lock']['idle_minutes'] = 20
        out = tc.leave_out_defaults(tcsettings.check(tc.operational(profile)))
        self.assertEqual(out['lock'], {'idle_minutes': 20})


class SwayConfigTest(unittest.TestCase):
    def test_no_binding_acts_and_the_lock_mode_is_kept(self):
        # P198, 25 December 2026 (the agreed list): Win+L does nothing ("not set by us"; its binding of 22 December
        # 2026 is gone, the lock is reached from the person's menu and by the idle lock); Alt+F4 and Ctrl+N do nothing.
        lines = [raw.strip() for raw in CONFIG.read_text(encoding='utf-8').splitlines()
                 if raw.strip() and not raw.strip().startswith('#')]
        binds = [line for line in lines if line.startswith(('bindsym', 'bindcode', 'bindswitch', 'bindgesture'))]
        # review, 22 December 2026: in the lock's mode the keys that close or quit Chromium do nothing either
        closing = ['bindsym --to-code ' + key + ' nop' for key in
                   ('Mod4+l', 'Ctrl+w', 'Ctrl+Shift+w', 'Ctrl+F4', 'Ctrl+q', 'Ctrl+Shift+q', 'Mod1+F4')]
        # 28 December 2026 (tcbox.py): the box mode's keys do nothing for a second (tests/test_thinclient_box.py)
        boxing = ['bindsym ' + key + ' nop' for key in
                  ('Return', 'KP_Enter', 'space', 'Escape', 'Tab', 'Shift+Tab', 'Shift+Return', 'Ctrl+Return',
                   'Mod1+Return', 'Shift+space', 'Ctrl+space')] + ['bindsym --to-code Mod1+F4 nop',
                                                                  'bindsym --to-code Ctrl+n nop']
        # 1 January 2027 (tcfrozen.py): the mode "thinclient-keys", only while the Desk answers key-taken: Ctrl+` and
        # Ctrl+Shift+` are "nop" with a mark (sway does nothing; tcwindow's watch hands the key to the Desk); the lock's
        # mode has no Ctrl+` binding, so there Ctrl+` reaches only the lock page
        handing = ['bindsym --to-code Ctrl+grave nop thinclient-app-next',
                   'bindsym --to-code Ctrl+Shift+grave nop thinclient-app-previous',
                   'bindsym --to-code Mod1+F4 nop', 'bindsym --to-code Ctrl+n nop']
        self.assertEqual(binds, ['bindsym --to-code Mod1+F4 nop', 'bindsym --to-code Ctrl+n nop'] + closing + boxing +
                         handing)
        self.assertNotIn('thinclient-lock now', '\n'.join(lines))
        self.assertTrue(all(re.search(r' nop( thinclient-app-(next|previous))?$', line) for line in binds),
                        'no key binding acts')
        start = lines.index('mode "thinclient-lock" {')
        self.assertEqual(lines[start + 1:start + 2 + len(closing)], closing + ['}'])
        self.assertTrue(all(line.endswith(' nop') for line in lines[start + 1:start + 1 + len(closing)]))
        self.assertEqual(tclock.MODE, 'thinclient-lock')

    def test_the_service_is_enabled_and_installed(self):
        customize = (MODULE / 'customize.sh').read_text(encoding='utf-8')
        self.assertIn('systemctl enable thinclient-lock.service', customize)
        unit = (RFS / 'etc/systemd/system/thinclient-lock.service').read_text(encoding='utf-8')
        self.assertIn('ExecStart=/usr/local/sbin/thinclient-lock serve', unit)
        self.assertIn('Restart=always', unit)



class StillPictureTest(unittest.TestCase):
    """The still picture on every covered monitor while the lock page starts (owner, 1 January 2027: "a"): our logo
    and "Locked. One moment.", drawn by tclock-wait on sway's background layer, the lock page's look."""

    def test_the_text(self):
        self.assertEqual(tclock.TEXTS['waiting'], 'Locked. One moment.')
        self.assertEqual(picture.TEXT, tclock.TEXTS['waiting'])

    def test_laid_out_and_coloured_as_the_lock_page(self):
        page = PAGE.read_text(encoding='utf-8')
        for piece in ('background:#fff;color:#1f2328;font:20px/1.4', 'gap:28px',
                      '.logo{width:min(30vw,38vh);height:min(18vw,22vh);background:center/contain no-repeat}'):
            self.assertIn(piece, page)
        self.assertEqual((picture.BACKGROUND, picture.INK), ((255, 255, 255), (0x1f, 0x23, 0x28)))
        spot = picture.layout(1920, 1080, 1)
        x, y, w, h = spot['logo']
        self.assertAlmostEqual(w, min(0.30 * 1920, 0.38 * 1080))
        self.assertAlmostEqual(h, min(0.18 * 1920, 0.22 * 1080))
        self.assertAlmostEqual(x, (1920 - w) / 2)
        self.assertAlmostEqual(y + h + 28 + 28 + y, 1080, msg='one column in the middle')
        self.assertEqual((spot['centre'], spot['font']), (960, 20))
        self.assertLess(y + h + 28, spot['baseline'])
        self.assertLess(spot['baseline'], y + h + 56)
        two = picture.layout(3840, 2160, 2)
        self.assertEqual([round(v, 6) for v in two['logo']], [round(2 * v, 6) for v in spot['logo']])
        self.assertEqual(two['font'], 40)

    def test_the_logo_is_the_one_the_start_page_shows(self):
        self.assertTrue((PAGES / 'logo.js').read_text(encoding='utf-8').startswith('window.TC_LOGO = '))
        self.assertEqual(picture.logo_path(str(PAGES)), str(PAGES / 'default-logo.svg'))
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, 'default-logo.svg').write_text('<svg/>', encoding='utf-8')
            self.assertEqual(picture.logo_path(tmp), os.path.join(tmp, 'default-logo.svg'), 'no logo.js')
            Path(tmp, 'builtin-logo.png').write_bytes(b'x')
            for named, want in (('builtin-logo.png', 'builtin-logo.png'), ('missing.svg', 'default-logo.svg'),
                                ('../etc/passwd', 'default-logo.svg'), ('', 'default-logo.svg')):
                Path(tmp, 'logo.js').write_text('window.TC_LOGO = ' + json.dumps(named) + ';\n', encoding='utf-8')
                self.assertEqual(picture.logo_path(tmp), os.path.join(tmp, want), named)

    def test_our_logo_is_read(self):
        box, shapes = picture.read_svg((PAGES / 'default-logo.svg').read_bytes())
        self.assertEqual(box, (0.0, 0.0, 572.0, 504.0))
        navy = [sh for sh in shapes if sh[0] == (0x1f, 0x3a, 0x5f)]
        orange = [sh for sh in shapes if sh[0] == (0xe8, 0x73, 0x1a)]
        self.assertEqual(len(navy) + len(orange), len(shapes))
        self.assertEqual(len(navy), 2)
        self.assertGreaterEqual(len(orange), 6)
        self.assertTrue(all(not sh[3] and sh[4] == 0 for sh in navy))
        self.assertTrue(all(sh[3] and sh[4] > 0 for sh in orange), 'even-odd, with its stroke of its own colour')
        for sh in shapes:
            for poly in sh[2]:
                for px, py in poly:
                    self.assertTrue(-1 <= px <= 573 and -1 <= py <= 505, (px, py))

    def test_what_it_does_not_draw_is_left_out_never_drawn_wrong(self):
        head = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
        for body in (b'<text>Hi</text>', b'<image href="x.png"/>', b'<path d="M0 0h5v5z" fill="url(#g)"/>',
                     b'<path d="M0 0h5v5z" filter="url(#f)"/>', b'<path d="M0 0h5v5z" fill="#000" stroke="#fff"/>',
                     b'<use href="#a"/>', b'<path d="M0 0h5v5z" fill="currentColor"/>'):
            with self.assertRaises(picture.Unsupported, msg=body):
                picture.read_svg(head + body + b'</svg>')
        for data in (b'<!DOCTYPE svg [<!ENTITY a "b">]><svg/>', b'not xml', b'<html/>',
                     b'<svg xmlns="http://www.w3.org/2000/svg"/>'):
            with self.assertRaises(picture.Unsupported, msg=data):
                picture.read_svg(data)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'logo.svg')
            path.write_bytes(head + b'<text>Hi</text></svg>')
            with mock.patch.object(picture, 'log'):
                self.assertIsNone(picture.load_logo(str(path)))
            self.assertIsNone(picture.load_logo(os.path.join(tmp, 'none.svg')))
        # coloured by a style sheet: left out, never drawn black
        for body in (b'<style>.a{fill:#e8731a}</style><path class="a" d="M0 0h5v5z"/>',
                     b'<path class="a" d="M0 0h5v5z"/>'):
            with self.assertRaises(picture.Unsupported, msg=body):
                picture.read_svg(head + body + b'</svg>')
        # out of range: huge or endless numbers, too many points, groups too deep
        for body in (b'<path d="M0 0h1e300v5z"/>', b'<circle r="1e999"/>', b'<g>' * 40 + b'<rect width="1" height="1"/>'
                     + b'</g>' * 40, b'<path d="M0 0' + b' 1 1' * (picture.POINTS_MOST + 1) + b'z"/>'):
            with self.assertRaises(picture.Unsupported, msg=body[:40]):
                picture.read_svg(head + body + b'</svg>')
        # an editor's own elements are no drawing
        _box, shapes = picture.read_svg(head + b'<x:view xmlns:x="urn:editor"/><rect width="4" height="2"/></svg>')
        self.assertEqual(len(shapes), 1)

    def test_paths_shapes_colours_and_transforms(self):
        self.assertEqual(picture.path_polys('M0 0h10v10H0z'), [[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]])
        self.assertEqual(picture.path_polys('m1 1 4 0 0 4z'), [[(1.0, 1.0), (5.0, 1.0), (5.0, 5.0)]])
        (arc,) = picture.path_polys('M0 5a5 5 0 0110 0z')          # the two flags written together: 0 and 1
        self.assertEqual(arc[-1], (10.0, 5.0))
        self.assertAlmostEqual(min(py for _, py in arc), 0.0, delta=0.05)     # over the top: sweep 1
        (curve,) = picture.path_polys('M0 0C0 10 10 10 10 0S20 -10 20 0Z')
        self.assertEqual(curve[-1], (20.0, 0.0))
        with self.assertRaises(picture.Unsupported):
            picture.path_polys('M0 0z 5 5')
        with self.assertRaises(picture.Unsupported):
            picture.path_polys('M0 0 L5')
        m = picture.transform('translate(10 20) scale(2)')
        self.assertEqual(picture._apply(m, [(1, 1)]), [(12.0, 22.0)])
        (turned,) = picture._apply(picture.transform('rotate(90)'), [(1, 0)])
        self.assertAlmostEqual(turned[0], 0.0)
        self.assertAlmostEqual(turned[1], 1.0)
        with self.assertRaises(picture.Unsupported):
            picture.transform('perspective(3)')
        self.assertEqual(picture.colour('#abc'), (0xaa, 0xbb, 0xcc))
        self.assertEqual(picture.colour('#1F3A5F'), (0x1f, 0x3a, 0x5f))
        self.assertEqual(picture.colour('rgb(100%, 0%, 50%)'), (255, 0, 128))
        self.assertIsNone(picture.colour('none'))
        _box, shapes = picture.read_svg(b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="10">'
                                        b'<g transform="translate(5 0)" style="fill:#ff0000"><circle cx="2" cy="2" r="1"/>'
                                        b'<rect width="4" height="4" rx="1"/><polygon points="0,0 1,0 1,1"/></g>'
                                        b'<ellipse cx="1" cy="1" rx="1" ry="2" fill="blue" opacity="0.5"/></svg>')
        self.assertEqual([sh[0] for sh in shapes], [(255, 0, 0)] * 3 + [(0, 0, 255)])
        self.assertEqual(shapes[-1][1], 0.5)
        self.assertTrue(all(px >= 4 for px, _ in shapes[0][2][0]), 'the group\'s translate')

    @staticmethod
    def png(width, height, kind, depth, raw, palette=None, interlace=0):
        def chunk(name, body):
            return struct.pack('>I', len(body)) + name + body + struct.pack('>I', zlib.crc32(name + body))
        data = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, depth, kind, 0, 0,
                                                                   interlace))
        if palette:
            data += chunk(b'PLTE', b''.join(bytes(p) for p in palette))
        return data + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')

    def test_a_png_logo(self):
        row = bytes((255, 0, 0, 255, 0, 255, 0, 128))
        raw = b'\x00' + row + b'\x02' + bytes(8)                 # the second row: "up", the same again
        width, height, rows = picture.read_png(self.png(2, 2, 6, 8, raw))
        self.assertEqual((width, height, rows), (2, 2, [row, row]))
        _w, _h, rows = picture.read_png(self.png(8, 1, 3, 1, b'\x00' + bytes((0b10100000,)),
                                                 palette=[(0, 0, 0), (255, 255, 255)]))
        self.assertEqual([rows[0][4 * i] for i in range(8)], [255, 0, 255, 0, 0, 0, 0, 0])
        for data in (self.png(2, 2, 6, 8, raw, interlace=1), self.png(2, 2, 6, 16, raw), b'GIF89a',
                     self.png(1001, 1000, 6, 8, b'')):
            with self.assertRaises(picture.Unsupported):
                picture.read_png(data)

    def test_the_picture_is_the_logo_and_the_line_on_white(self):
        logo = picture.load_logo(str(PAGES / 'default-logo.svg'))
        self.assertEqual(logo[0], 'svg')
        try:
            font = tcmark.Font.load(picture.FONTS)
        except tcmark.FontError:
            font = None                         # a test machine without DejaVu: the logo part only
        width, height = 320, 240
        data = picture.picture(width, height, 1, logo, font)
        self.assertEqual(len(data), width * height * 4)

        def px(x, y):
            i = (y * width + x) * 4
            return tuple(data[i:i + 4])
        self.assertTrue(all(data[i] == 255 for i in range(3, len(data), 4)), 'opaque')
        for corner in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
            self.assertEqual(px(*corner), (255, 255, 255, 255))
        spot = picture.layout(width, height, 1)
        x, y, w, h = spot['logo']
        inside = {px(a, b) for a in range(int(x), int(x + w)) for b in range(int(y), int(y + h))}
        self.assertIn((0x5f, 0x3a, 0x1f, 255), inside, 'navy (BGRA)')
        self.assertIn((0x1a, 0x73, 0xe8, 255), inside, 'orange (BGRA)')
        for b in range(0, int(y) - 1):
            self.assertEqual({px(a, b) for a in range(width)}, {(255, 255, 255, 255)}, 'nothing above the logo')
        if font is not None:
            line = {px(a, b) for a in range(width) for b in range(int(spot['baseline']) - 12, int(spot['baseline']))}
            self.assertIn((0x28, 0x23, 0x1f, 255), line, 'the line in the lock page\'s ink')

    def test_a_logo_that_fails_while_it_is_drawn_leaves_the_line_alone(self):
        broken = ('svg', ((0.0, 0.0, 1.0, 1.0), [((0, 0, 0), 1.0, [[(0.0, 0.0), (float('nan'), 1.0), (1.0, 1.0)]],
                                                  False, 0.0)]))
        with mock.patch.object(picture, 'log') as said:
            data = picture.picture(64, 48, 1, broken, None)
        self.assertEqual(set(data), {255}, 'no half logo: white all over (no font here)')
        self.assertTrue(said.called)

    def test_one_surface_on_every_monitor_on_the_background_layer_without_keys_or_input(self):
        class Sock:
            def __init__(self):
                self.sent = []

            def sendall(self, data):
                self.sent.append(data)

        def sent(sock):
            out = []
            for data in sock.sent:
                obj, word = struct.unpack_from('=II', data)
                out.append((obj, word & 0xffff, data[8:]))
            return out

        def announce(screens, name, interface, version):
            return screens.event(screens.registry, 0, struct.pack('=I', name) + picture._string(interface) +
                                 struct.pack('=I', version))
        sock = Sock()
        screens = picture.Screens(sock)
        screens.start()
        for n, (interface, version) in enumerate((('wl_compositor', 4), ('wl_shm', 1), ('zwlr_layer_shell_v1', 4),
                                                  ('wl_output', 3)), 1):
            announce(screens, n, interface, version)
        self.assertEqual(screens.event(screens.pending_sync, 0, struct.pack('=I', 0)), 'synced')
        self.assertTrue(screens.ready())
        (first,) = screens.outputs
        layers = [struct.unpack_from('=IIII', m[2]) for m in sent(sock) if m[0] == screens.shell and m[1] == 0]
        self.assertEqual(len(layers), 1)
        ((layer, surface, output, level),) = layers
        self.assertEqual((output, level), (first, picture.BACKGROUND_LAYER))
        self.assertEqual(picture.BACKGROUND_LAYER, 0)
        asks = sent(sock)
        self.assertIn((layer, 1, struct.pack('=I', 15)), asks, 'anchored to every edge: the whole monitor')
        self.assertIn((layer, 4, struct.pack('=I', 0)), asks, 'never the keyboard')
        self.assertTrue([m for m in asks if m[0] == surface and m[1] == 5], 'an empty input region')
        announce(screens, 9, 'wl_output', 3)                  # a monitor that comes meanwhile gets one too
        self.assertEqual(len([m for m in sent(sock) if m[0] == screens.shell and m[1] == 0]), 2)
        self.assertEqual(screens.event(layer, 0, struct.pack('=III', 7, 1920, 1080)), ('draw', first))
        self.assertIn((layer, 6, struct.pack('=I', 7)), sent(sock))
        self.assertEqual(screens.outputs[first]['size'], (1920, 1080))
        screens.event(layer, 1, b'')                          # the monitor went
        self.assertIn((surface, 0, b''), sent(sock))
        self.assertNotIn(first, screens.outputs)

    def test_it_goes_by_itself_when_the_screen_is_not_locked(self):
        with mock.patch.object(picture.tcmark, 'screen_locked', return_value=False):
            self.assertEqual(picture.main(), 0)

    def test_no_new_package_and_started_as_the_kiosk_user(self):
        tree = ast.parse((LIB / 'tclock-wait').read_text(encoding='utf-8'))
        names = {a.name.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for a in node.names}
        names |= {node.module.split('.')[0] for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertLessEqual(names, {'math', 'mmap', 'os', 're', 'select', 'socket', 'struct', 'sys', 'time', 'zlib',
                                     'xml', 'tclock', 'tcmark', 'tcwayland'})
        self.assertIn('chmod 755 "$root/usr/local/sbin/thinclient-lock" "$root/usr/local/lib/thinclient/tclock-wait"',
                      (MODULE / 'customize.sh').read_text(encoding='utf-8'))
        self.assertEqual(lockd.PICTURE_PROGRAM, '/usr/local/lib/thinclient/tclock-wait')
        system = object.__new__(lockd.System)
        system.kiosk = mock.Mock(pw_uid=1001, pw_gid=1001)
        with mock.patch.object(lockd.tcwindow, 'wayland_display', return_value='/run/user/1001/wayland-1'), \
                mock.patch.object(lockd.os.path, 'exists', return_value=False), \
                mock.patch.object(lockd.subprocess, 'Popen') as popen:
            system.start_picture()
        args, kw = popen.call_args
        self.assertEqual(args[0], ['/usr/bin/python3', lockd.PICTURE_PROGRAM])
        self.assertEqual((kw['user'], kw['group'], kw['extra_groups']), (1001, 1001, []), 'none of root\'s groups')
        self.assertEqual(kw['env']['WAYLAND_DISPLAY'], '/run/user/1001/wayland-1')
        with mock.patch.object(lockd.tcwindow, 'wayland_display', return_value=None):
            with self.assertRaises(OSError):
                system.start_picture()

if __name__ == '__main__':
    unittest.main()
