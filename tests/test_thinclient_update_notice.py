"""The "restart to finish the update" notice (P258; owner, 15 December 2026): the signed setting update.remind_hours
(default, range, left out of the signed file at its default, ignored by older images, applied without a restart), the
marker thinclient-stick leaves after writing an update, the notice's logic (shown, Later, Restart now at the sign-in
page and on the Desk, Stay signed in, never during a write, never by itself), thinclient-profile-ctl's requests and
restart, the kiosk helper's messages, and the extension's two scripts (run with node and a fake browser). The image's
own files are imported for real; systemctl, the clock and the browser are faked. The virtual PC check is in
docs/guides/thin-clients.md, section 10. Written with AI assistance (Claude)."""
import contextlib
import copy
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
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
sys.path.insert(0, str(MODULE))
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True
os.environ['THINCLIENT_LIB'] = str(LIB)
import stick_manifest  # noqa: E402
import thinclient as tc  # noqa: E402
import tcsession  # noqa: E402
import tcsettings  # noqa: E402
import tcupdate  # noqa: E402
import tcweb  # noqa: E402
import tcwindow  # noqa: E402

DESK = 'https://desk.example.com/'


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


settings_mod = load('thinclient_settings_p258', RFS / 'usr/local/sbin/thinclient-settings')
ctl_mod = load('thinclient_profile_ctl_p258', RFS / 'usr/local/sbin/thinclient-profile-ctl')
host_mod = load('thinclient_consent_host_p258', RFS / 'usr/local/sbin/thinclient-consent-host')


class Clock:
    def __init__(self, now=1_800_000_000):
        self.now = now

    def __call__(self):
        return self.now


class Settings(unittest.TestCase):
    def test_default_in_one_place_and_range(self):
        # the group also holds the Windows jobs' idle time: unused since 23 December 2026 (Windows jobs removed), still
        # accepted so signed settings that name it are not refused; and the switch for phone-approved updates (owner's
        # choice B, 25 December 2026: None = off; tests/test_thinclient_phone_update.py), never in update-notice.json
        self.assertEqual(tcsettings.DEFAULTS['update'], {'remind_hours': 4, 'windows_job_idle_minutes': 0,
                                                         'phone_approval': None})
        self.assertEqual(tc.DEFAULTS['update'], {'remind_hours': 4, 'windows_job_idle_minutes': 0,
                                                 'phone_approval': None})
        self.assertEqual(tcsettings.LIMITS['update.remind_hours'], (1, 24))
        self.assertEqual(tcsettings.check({'desk_url': DESK})['update'], {'remind_hours': 4,
                                                                         'windows_job_idle_minutes': 0,
                                                                         'phone_approval': None})
        for bad in ({'remind_hours': 0}, {'remind_hours': 25}, {'remind_hours': True}, {'remind_hours': 1.5},
                    {'remind_hours': '4'}, {'snooze_hours': 2}):
            with self.assertRaises(tcsettings.SettingsError, msg=bad):
                tcsettings.check({'desk_url': DESK, 'update': bad})
        for good in (1, 24):
            self.assertEqual(tcsettings.check({'update': {'remind_hours': good}})['update']['remind_hours'], good)
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'update': {'remind_hours': 25}})
        with self.assertRaises(tc.ProfileError):
            tc.check_profile({'update': {'colour': 1}})

    def test_a_file_without_it_is_taken(self):
        self.assertEqual(tcsettings.check({'desk_url': DESK, 'power': {'poweroff_minutes': 0}})['update'],
                         {'remind_hours': 4, 'windows_job_idle_minutes': 0, 'phone_approval': None})

    def test_left_out_of_the_signed_file_at_its_default(self):
        # Images before P222 refuse names they do not know, images since P222 leave them out: at its default the group
        # is not in the file at all, so every image in use takes it.
        self.assertNotIn('update', tc.settings_file(tc.check_profile({}), 3))
        self.assertNotIn('update', tc.settings_file(tc.check_profile({'update': {'remind_hours': 4}}), 3))
        signed = tc.settings_file(tc.check_profile({'update': {'remind_hours': 8}}), 3)
        self.assertEqual(signed['update'], {'remind_hours': 8})
        self.assertEqual(tcsettings.check(signed)['update'], {'remind_hours': 8, 'windows_job_idle_minutes': 0,
                                                              'phone_approval': None})

    def test_an_image_without_p258_ignores_the_group(self):
        saved_defaults, saved_groups = tcsettings.DEFAULTS, tcsettings.GROUPS
        try:
            tcsettings.DEFAULTS = {k: v for k, v in copy.deepcopy(saved_defaults).items() if k != 'update'}
            tcsettings.GROUPS = tuple(g for g in saved_groups if g != 'update')
            ignored = []
            out = tcsettings.merged({'desk_url': DESK, 'update': {'remind_hours': 8}}, ignored)
            self.assertEqual(ignored, ['update'])
            self.assertNotIn('update', out)
            with self.assertRaises(tcsettings.SettingsError):      # the strict check (signing tool, pre-P222 images)
                tcsettings.merged({'desk_url': DESK, 'update': {'remind_hours': 8}})
        finally:
            tcsettings.DEFAULTS, tcsettings.GROUPS = saved_defaults, saved_groups
        ignored = []
        out = tcsettings.check({'update': {'remind_hours': 2, 'quiet_hours': 5}}, ignored)
        self.assertEqual((ignored, out['update']['remind_hours']), (['update.quiet_hours'], 2))

    def test_its_file_is_applied_without_a_restart(self):
        s = tcsettings.check({'desk_url': DESK, 'update': {'remind_hours': 2}})
        text, group = tcsettings.files(s)[tcsettings.UPDATE_NOTICE_FILE.lstrip('/')]
        self.assertEqual((json.loads(text), group), ({'remind_hours': 2, 'windows_job_idle_minutes': 0}, 'update'))
        self.assertEqual(settings_mod.RESTART['update'], [])
        with tempfile.TemporaryDirectory() as root:
            tcsettings.apply(s, root)
            path = os.path.join(root, tcsettings.UPDATE_NOTICE_FILE.lstrip('/'))
            self.assertEqual(tcupdate.settings(path), {'remind_hours': 2})
            changed = tcsettings.apply(tcsettings.check({'desk_url': DESK, 'update': {'remind_hours': 6}}), root)
            self.assertEqual(changed, {'update'})
            self.assertEqual(tcupdate.settings(path), {'remind_hours': 6})

    def test_a_bad_or_missing_file_reads_safely(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'update-notice.json')
            self.assertEqual(tcupdate.settings(path), {'remind_hours': 4})
            Path(path).write_text('{"remind_hours": 99}')
            self.assertEqual(tcupdate.settings(path), {'remind_hours': 24})
            Path(path).write_text('{"remind_hours": true}')
            self.assertEqual(tcupdate.settings(path), {'remind_hours': 4})
            Path(path).write_text('[')
            self.assertEqual(tcupdate.settings(path), {'remind_hours': 4})
            self.assertEqual(tcupdate.remind_seconds(path, test=''), 4 * 3600)
            self.assertEqual(tcupdate.remind_seconds(path, test='60'), 60)     # a virtual PC's test only
            self.assertEqual(tcupdate.remind_seconds(path, test='x'), 4 * 3600)


class Marker(unittest.TestCase):
    def test_round_trip_and_bad_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'update-ready.json')
            self.assertIsNone(tcupdate.read_ready(path))
            tcupdate.write_ready('20261215-a', 'B', path)
            self.assertEqual(tcupdate.read_ready(path), {'version': '20261215-a', 'slot': 'B'})
            for text in ('nope', '[]', '{"version": ""}', '{"version": 3}'):
                Path(path).write_text(text)
                self.assertIsNone(tcupdate.read_ready(path), text)


class StickWritesTheMarker(unittest.TestCase):
    """thinclient-stick update leaves the marker once the new version is in the spare slot, and only then."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / 'cmdline').write_text('boot=live toram tc_slot=A quiet\n', encoding='utf-8')
        (self.root / 'run').mkdir()
        env = {'THINCLIENT_CMDLINE': str(self.root / 'cmdline'),
               'THINCLIENT_UPDATE_READY': str(self.root / 'run' / 'update-ready.json')}
        with mock.patch.dict(os.environ, env):
            self.mod = load('thinclient_stick_p258', RFS / 'usr/local/sbin/thinclient-stick')
        self.parts = {name: self.root / name for name in ('TC_EFI', 'TC_A', 'TC_B')}
        for path in self.parts.values():
            path.mkdir()
        (self.parts['TC_EFI'] / 'EFI/debian').mkdir(parents=True)
        self.state = self.parts['TC_EFI'] / 'EFI/debian/grubenv'
        self.mod.write_state(str(self.state), {'slot': 'A', 'trial': '', 'tries': '0', 'version_a': 'v1',
                                               'version_b': ''})

        @contextlib.contextmanager
        def mounted(label, rw=True):
            yield str(self.parts[label])
        for name, value in (('mounted', mounted), ('verify_manifest', lambda *a: True),
                            ('sd_sync', lambda: None), ('sealed_for_next', lambda what: True)):
            patch = mock.patch.object(self.mod, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def conf(self, corrupt=False):
        site = self.root / 'site'
        (site / 'v2').mkdir(parents=True)
        for name, data in (('vmlinuz', b'k' * 100), ('initrd.img', b'i' * 200), ('filesystem.squashfs', b's' * 5000)):
            (site / 'v2' / name).write_bytes(data)
        info = stick_manifest.manifest(site, 'v2')
        if corrupt:
            (site / 'v2' / 'vmlinuz').write_bytes(b'x' * 100)
        (site / 'latest.json').write_text(json.dumps(info), encoding='utf-8')
        (site / 'latest.json.sig').write_bytes(b'sig')
        return {'update_url': site.as_uri(), 'update_max_kbps': 0}

    def test_the_marker_after_a_written_update(self):
        marker = self.root / 'run' / 'update-ready.json'
        self.assertEqual(self.mod.update(self.conf()), 0)
        self.assertEqual(tcupdate.read_ready(str(marker)), {'version': 'v2', 'slot': 'B'})

    def test_no_marker_when_the_update_is_refused(self):
        self.assertEqual(self.mod.update(self.conf(corrupt=True)), 3)
        self.assertFalse((self.root / 'run' / 'update-ready.json').exists())

    def test_no_folder_no_marker_and_the_update_still_counts(self):
        shutil.rmtree(self.root / 'run')
        self.assertEqual(self.mod.update(self.conf()), 0)
        self.assertEqual(self.mod.read_state(str(self.state))['trial'], 'B')


class NoticeLogic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ready = os.path.join(self.tmp.name, 'update-ready.json')
        self.conf = os.path.join(self.tmp.name, 'update-notice.json')
        self.clock = Clock()
        self.n = tcupdate.Notice(self.clock, self.ready, self.conf, test_seconds='')
        self.idle = lambda: False

    def make_ready(self):
        tcupdate.write_ready('v2', 'B', self.ready)

    def test_nothing_without_an_update(self):
        self.assertEqual(self.n.status()['show'], False)
        self.assertEqual(self.n.later()['show'], False)
        with self.assertRaises(tcupdate.Refused) as caught:
            self.n.restart(True, True, False)
        self.assertEqual(caught.exception.code, 'no-update')
        self.assertFalse(self.n.due(False, self.idle))

    def test_shown_once_written_and_later_hides_it_for_remind_hours(self):
        self.make_ready()
        st = self.n.status()
        self.assertEqual((st['ready'], st['show'], st['version'], st['text']),
                         (True, True, 'v2', 'An update is ready. Restart to finish it.'))
        Path(self.conf).write_text('{"remind_hours": 2}')
        self.assertEqual(self.n.later()['later_seconds'], 7200)
        self.assertFalse(self.n.status()['show'])
        self.clock.now += 7199
        self.assertFalse(self.n.status()['show'])
        self.clock.now += 1
        self.assertTrue(self.n.status()['show'])

    def test_never_restarts_by_itself(self):
        self.make_ready()
        for _ in range(100):
            self.clock.now += 3600
            self.assertFalse(self.n.due(False, self.idle))

    def test_restart_now_at_the_sign_in_page(self):
        self.make_ready()
        self.assertEqual(self.n.restart(False, False, False)['restart'], 'now')
        self.assertFalse(self.n.status()['show'])
        self.assertTrue(self.n.due(False, self.idle))
        self.assertFalse(self.n.due(False, self.idle))       # once

    def test_restart_now_on_the_desk_waits_for_the_sign_out(self):
        self.make_ready()
        self.assertEqual(self.n.restart(True, True, False)['restart'], 'after-sign-out')
        self.assertTrue(self.n.pending())
        self.clock.now += 60
        self.assertFalse(self.n.due(True, self.idle))         # still signed in (the save notice is open)
        self.assertFalse(self.n.due(False, self.idle))        # signed out a moment ago: the sign-out requests first
        self.clock.now += tcupdate.SIGNOUT_SECONDS - 1
        self.assertFalse(self.n.due(False, self.idle))
        self.clock.now += 1
        self.assertTrue(self.n.due(False, self.idle))

    def test_stay_signed_in_restarts_nothing_and_the_notice_comes_back(self):
        self.make_ready()
        self.n.restart(True, True, False)
        self.assertFalse(self.n.status()['show'])
        for _ in range(tcupdate.PENDING_SECONDS // 5 + 2):
            self.clock.now += 5
            self.assertFalse(self.n.due(True, self.idle))
        self.assertFalse(self.n.pending())
        self.assertTrue(self.n.status()['show'])
        self.clock.now += 3600
        self.assertFalse(self.n.due(False, self.idle))        # a later sign-out does not restart

    def test_refused_while_written_or_while_signed_in_without_the_desk(self):
        self.make_ready()
        with self.assertRaises(tcupdate.Refused) as caught:
            self.n.restart(False, False, True)
        self.assertEqual(caught.exception.code, 'busy')
        with self.assertRaises(tcupdate.Refused) as caught:
            self.n.restart(False, True, False)
        self.assertEqual(caught.exception.code, 'signed-in')
        self.assertFalse(self.n.pending())

    def test_an_update_written_meanwhile_holds_the_restart(self):
        self.make_ready()
        self.n.restart(False, False, False)
        self.assertFalse(self.n.due(False, lambda: True))
        self.assertTrue(self.n.due(False, self.idle))


# ---------- thinclient-profile-ctl ----------

class User:
    def __init__(self, uid):
        self.pw_uid, self.pw_gid = uid, uid


class FakeSystem:
    def __init__(self):
        self.personal, self.kiosk = User(1201), User(1000)
        self.calls, self.writing = [], False

    def __getattr__(self, name):        # the personal session's actions are not used here
        return lambda *a, **k: self.calls.append((name,) + a) or True

    def busy(self):
        return self.writing

    def reboot(self):
        self.calls.append(('reboot',))

    def restart_kiosk(self, delay=0):
        self.calls.append(('restart-kiosk', delay))


class Window(tcwindow.Compositor):
    name, supports_web = 'fake', True


class ProfileCtl(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.clock, self.system = Clock(), FakeSystem()
        self.ready = str(t / 'update-ready.json')
        notice = tcupdate.Notice(self.clock, self.ready, str(t / 'update-notice.json'), test_seconds='')
        self.offer = {'personal': False, 'until': None}
        self.ctl = ctl_mod.Ctl(self.system, Window(), tcsession.Log(str(t / 'sessions'), self.clock), clock=self.clock,
                               post=lambda event: ('ok', {}), offer=lambda: dict(self.offer), base=str(t / 'personal'),
                               settings_path=str(t / 'none.json'), company_path=str(t / 'none'),
                               offer_sign=str(t / 'pages' / 'personal-offered.js'), device='thinclient-abcdef',
                               zone='UTC', update=notice)
        self.ctl.spawn = lambda call: None

    def call(self, verb, args=None, uid=1000):
        return self.ctl.dispatch(uid, {'verb': verb, 'args': args or {}})

    def reboots(self):
        return self.system.calls.count(('reboot',))

    def test_the_kiosk_user_reads_the_state_and_later(self):
        self.assertFalse(self.call('update')['show'])
        tcupdate.write_ready('v2', 'B', self.ready)
        self.assertTrue(self.call('update')['show'])
        self.assertFalse(self.call('update-later')['show'])
        self.clock.now += 4 * 3600
        self.assertTrue(self.call('update')['show'])

    def test_restart_now_at_the_sign_in_page_restarts_at_once(self):
        tcupdate.write_ready('v2', 'B', self.ready)
        self.assertEqual(self.call('update-restart', {'signout': False})['restart'], 'now')
        self.assertEqual(self.reboots(), 1)

    def test_restart_now_on_the_desk_restarts_after_the_desks_sign_out(self):
        tcupdate.write_ready('v2', 'B', self.ready)
        self.ctl.status(desk=True)                      # a signed-in Desk reported in
        self.offer = {'personal': True, 'until': None}  # Personal offered: a sign-out would restart the kiosk
        self.ctl.refresh_offer()
        self.assertEqual(self.call('update-restart', {'signout': True})['restart'], 'after-sign-out')
        self.ctl.update_tick()
        self.assertEqual(self.reboots(), 0)
        self.call('end', {'reason': 'sign-out'})        # the Desk's sign-out went ahead (after its save notice)
        self.assertNotIn('restart-kiosk', [c[0] for c in self.system.calls], 'a restart follows instead')
        self.ctl.update_tick()
        self.assertEqual(self.reboots(), 0)
        self.clock.now += tcupdate.SIGNOUT_SECONDS
        self.ctl.update_tick()
        self.assertEqual(self.reboots(), 1)

    def test_refusals(self):
        with self.assertRaises(tcweb.CtlError) as caught:
            self.call('update-restart', {'signout': True})
        self.assertEqual((caught.exception.code, caught.exception.status), ('no-update', 409))
        tcupdate.write_ready('v2', 'B', self.ready)
        self.ctl.status(desk=True)
        with self.assertRaises(tcweb.CtlError) as caught:
            self.call('update-restart', {'signout': False})
        self.assertEqual(caught.exception.code, 'signed-in')
        self.system.writing = True
        with self.assertRaises(tcweb.CtlError) as caught:
            self.call('update-restart', {'signout': True})
        self.assertEqual(caught.exception.code, 'busy')
        self.assertEqual(self.reboots(), 0)

    def test_real_system_reboots_and_knows_what_writes(self):
        system = ctl_mod.System.__new__(ctl_mod.System)
        runs = []
        system.run = lambda command, data=None, ok=(0,): runs.append(command) or True
        with mock.patch.object(ctl_mod.threading, 'Timer', lambda delay, f: mock.Mock(start=f)):
            system.reboot()
        self.assertEqual(runs, [['systemctl', 'reboot']])
        with mock.patch.object(ctl_mod.tcpower, 'busy', return_value=True) as busy:
            self.assertTrue(system.busy())
        busy.assert_called_once()


class Helper(unittest.TestCase):
    def test_messages_map_to_profile_ctl(self):
        asked = []

        def call(verb, args):
            asked.append((verb, args))
            if verb == 'update-restart':
                return {'ok': True, 'ready': True, 'show': False, 'restart': 'now', 'secret': 'x'}
            return {'ok': True, 'ready': True, 'show': True, 'version': 'v2', 'text': tcupdate.TEXT}
        self.assertEqual(host_mod.update_answer({'type': 'update-status'}, call),
                         {'type': 'update', 'ready': True, 'show': True, 'version': 'v2', 'text': tcupdate.TEXT})
        host_mod.update_answer({'type': 'update-later'}, call)
        out = host_mod.update_answer({'type': 'update-restart', 'signout': 'yes'}, call)
        self.assertEqual(out, {'type': 'update-restart', 'ok': True, 'ready': True, 'show': False, 'restart': 'now'})
        self.assertEqual(asked, [('update', {}), ('update-later', {}), ('update-restart', {'signout': False})])

    def test_refusals_and_a_service_that_does_not_answer(self):
        def refuse(verb, args):
            raise tcweb.CtlError('signed-in', 'Sign out first, then restart.', 409)
        self.assertEqual(host_mod.update_answer({'type': 'update-restart', 'signout': True}, refuse),
                         {'type': 'update-restart', 'ok': False, 'error': 'signed-in',
                          'message': 'Sign out first, then restart.'})
        self.assertEqual(host_mod.update_answer({'type': 'update-status'}, refuse),
                         {'type': 'update', 'ready': False, 'show': False})

    def test_a_service_not_running_gets_the_fixed_line_never_its_own_words(self):
        def down(verb, args):
            raise tcweb.CtlError('not-running', 'the Browser is not running on this thin client', 503)
        self.assertEqual(host_mod.update_answer({'type': 'update-restart', 'signout': False}, down),
                         {'type': 'update-restart', 'ok': False, 'error': 'failed',
                          'message': 'The restart could not be started. Try again in a minute.'})

        def busy(verb, args):
            raise tcweb.CtlError('busy', 'some other words of the service', 409)
        self.assertEqual(host_mod.update_answer({'type': 'update-restart', 'signout': False}, busy)['message'],
                         'An update is being written. Try again in a minute.')

    def test_the_notice_shows_only_the_helpers_own_texts(self):
        script = (EXTENSION / 'update-notice.js').read_text(encoding='utf-8')
        said = re.search(r'const SAID = \[(.*?)\];', script, re.S).group(1)
        self.assertEqual(sorted(re.findall(r"'([^']*)'", said)), sorted(host_mod.UPDATE_TEXTS.values()))
        self.assertIn(f"const FAILED = '{host_mod.UPDATE_NOT_STARTED}';", script)
        for code, text in ((c, t) for c, t in host_mod.UPDATE_TEXTS.items() if c != 'not-answered'):
            self.assertIn(text, (LIB / 'tcupdate.py').read_text(encoding='utf-8'), code)   # tcupdate's own refusals

    def test_a_restart_asked_but_not_answered_in_time_promises_nothing_wrong(self):
        def hang(verb, args):
            raise tcweb.Unanswered('not-running', 'the Browser did not answer', 503)
        self.assertEqual(host_mod.update_answer({'type': 'update-restart', 'signout': False}, hang),
                         {'type': 'update-restart', 'ok': False, 'error': 'not-answered',
                          'message': 'No answer yet. The PC may still restart.'})
        self.assertEqual(host_mod.update_answer({'type': 'update-status'}, hang),
                         {'type': 'update', 'ready': False, 'show': False})


# ---------- the extension, with node ----------

BACKGROUND = r"""
const fs = require('fs'); const vm = require('vm');
const [script] = process.argv.slice(1);
const posted = [], told = [], replies = []; let native = null, runtime = null;
const chrome = {
  runtime: {onConnect: {addListener: () => {}},
            connectNative: () => ({onMessage: {addListener: (f) => { native = f; }}, onDisconnect: {addListener: () => {}},
                                   postMessage: (m) => posted.push(m)}),
            onMessage: {addListener: (f) => { runtime = f; }}, getURL: (x) => x, id: 'x', lastError: undefined},
  tabs: {query: (q, cb) => cb([{id: 1}, {id: 2}]), sendMessage: (id, m) => {
           // the keys' own start-up messages (every tab's ctrl-words-armed, the Desk's desk-hello-again) are not the notice
           if (!['ctrl-words-armed', 'desk-hello-again'].includes(m.type)) told.push([id, m.type, m.show]); }, update: () => {},
         onCreated: {addListener: () => {}}, onUpdated: {addListener: () => {}}, onRemoved: {addListener: () => {}}},
  webNavigation: {onErrorOccurred: {addListener: () => {}}, onCommitted: {addListener: () => {}}}, webRequest: {onCompleted: {addListener: () => {}}},
  windows: {onCreated: {addListener: () => {}}},
};
const intervals = [];   // every setInterval's period (P198's fault round has its own)
vm.runInNewContext(fs.readFileSync(script, 'utf-8'), {chrome, fetch: () => Promise.reject(new Error('no')),
  setTimeout: () => 0, setInterval: (f, ms) => { intervals.push(ms); }, Map, Date, URL, console});
const tab = {tab: {id: 1}, id: 'x'};
native({type: 'update', ready: true, show: true, version: 'v2'});
native({type: 'update', ready: true, show: true, version: 'v2'});     // unchanged: not sent again
runtime({type: 'update-hello'}, tab, (r) => replies.push(['hello', r && r.show]));
runtime({type: 'update-later'}, tab, () => {});
const waits = runtime({type: 'update-restart', signout: true}, tab, (r) => replies.push(['restart', r.restart]));
native({type: 'update-restart', ok: true, restart: 'after-sign-out'});
runtime({type: 'update-later'}, {tab: {id: 1}, id: 'other'}, () => {});   // not our extension: ignored
process.stdout.write(JSON.stringify({posted, told, replies, waits, intervals}));
"""

NOTICE = r"""
const fs = require('fs'); const vm = require('vm');
const [script, signout] = process.argv.slice(1);
const sent = [], out = {clicked: 0, focused: 0};
let onMessage = null, restartReply = null;
function el(tag) {
  const e = {tag, children: [], listeners: {}, style: {}, hidden: false, textContent: '', parent: null,
    append(...c) { c.forEach((x) => { x.parent = e; e.children.push(x); }); },
    remove() { if (e.parent) e.parent.children = e.parent.children.filter((x) => x !== e); e.parent = null; },
    addEventListener(t, f) { (e.listeners[t] = e.listeners[t] || []).push(f); },
    setAttribute(k, v) { e[k] = v; }, attachShadow() { const r = el('#shadow'); e.shadow = r; return r; },
    focus() { out.focused += 1; }, click() { out.clicked += 1; }};
  return e;
}
const body = el('body');
const signoutButton = signout === 'yes' ? el('button') : null;
const document = {body, documentElement: body, createElement: el, getElementById: (id) => id === 'ph-signout' ? signoutButton : null};
const chrome = {runtime: {lastError: undefined, onMessage: {addListener: (f) => { onMessage = f; }},
  sendMessage: (m, cb) => { sent.push(m); if (m.type === 'update-hello' && cb) cb({type: 'update', show: true, text: 'An update is ready. Restart to finish it.'});
                            if (m.type === 'update-restart') restartReply = cb; }}};
const win = {}; win.top = win; win.opener = null;
// colours.js runs before update-notice.js in the same world (the manifest)
vm.runInNewContext(fs.readFileSync(require('path').join(require('path').dirname(script), 'colours.js'), 'utf-8') + '\n' +
  fs.readFileSync(script, 'utf-8'), {chrome, document, window: win});
const find = (n, text) => { if (n.textContent === text) return n; for (const c of (n.children || []).concat(n.shadow ? [n.shadow] : [])) { const f = find(c, text); if (f) return f; } return null; };
const press = (b, trusted) => { const md = {defaultPrevented: false, preventDefault() { md.defaultPrevented = true; }};
  (b.listeners.mousedown || []).forEach((f) => f(md)); (b.listeners.click || []).forEach((f) => f({isTrusted: trusted})); return md.defaultPrevented; };
out.shown = !!find(body, 'An update is ready. Restart to finish it.');
out.tabIndex = find(body, 'Later').tabIndex;
press(find(body, 'Later'), false);                 // a script's click counts for nothing
out.afterFakeClick = sent.map((m) => m.type);
out.keepsFocus = press(find(body, 'Later'), true);
out.hiddenAfterLater = !find(body, 'Later');
onMessage({type: 'update', show: true, text: 'An update is ready. Restart to finish it.'});
press(find(body, 'Restart now'), true);
restartReply(signout === 'yes' ? {ok: true, restart: 'after-sign-out'} : {ok: false, message: 'Sign out first, then restart.'});
out.note = find(body, 'Sign out first, then restart.') ? 'refused shown' : '';
if (signout !== 'yes') {          // an answer not on the notice's own list: its fixed line, never the words
  press(find(body, 'Restart now'), true);
  restartReply({ok: false, message: 'the Browser is not running on this thin client'});
  out.internal = !!find(body, 'the Browser is not running on this thin client');
  out.fallback = !!find(body, 'The restart could not be started. Try again in a minute.');
}
out.hiddenAfterRestart = !find(body, 'Restart now');
onMessage({type: 'update', show: false}); out.hiddenWhenNotShown = !find(body, 'Later');
out.sent = sent;
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which('node'), 'Node is not installed')
class Extension(unittest.TestCase):
    def node(self, harness, *args):
        done = subprocess.run(['node', '-e', harness, *args], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_background_passes_the_notice_on(self):
        out = self.node(BACKGROUND, str(EXTENSION / 'background.js'))
        self.assertEqual(out['intervals'].count(30000), 1)   # the question every 30 seconds
        self.assertEqual(out['told'], [[1, 'update', True], [2, 'update', True]])     # once, to every tab
        self.assertEqual(out['replies'], [['hello', True], ['restart', 'after-sign-out']])
        self.assertIs(out['waits'], True)
        types = [m['type'] for m in out['posted']]
        self.assertEqual(types.count('update-later'), 1)
        self.assertIn({'type': 'update-restart', 'signout': True}, out['posted'])
        self.assertIn('update-status', types)

    def test_on_the_desk_restart_runs_the_desks_own_sign_out(self):
        out = self.node(NOTICE, str(EXTENSION / 'update-notice.js'), 'yes')
        self.assertTrue(out['shown'])
        self.assertEqual(out['tabIndex'], -1)
        self.assertEqual(out['afterFakeClick'], ['update-hello'])
        self.assertTrue(out['keepsFocus'])
        self.assertTrue(out['hiddenAfterLater'])
        self.assertEqual(out['sent'][1:], [{'type': 'update-later'}, {'type': 'update-restart', 'signout': True}])
        self.assertEqual(out['clicked'], 1)            # #ph-signout: the Desk's sign-out with its save notice
        self.assertTrue(out['hiddenAfterRestart'])
        self.assertEqual(out['focused'], 0)

    def test_elsewhere_restart_asks_without_a_sign_out_and_shows_a_refusal(self):
        out = self.node(NOTICE, str(EXTENSION / 'update-notice.js'), 'no')
        self.assertEqual(out['sent'][-1], {'type': 'update-restart', 'signout': False})
        self.assertEqual(out['clicked'], 0)
        self.assertEqual(out['note'], 'refused shown')
        self.assertFalse(out['internal'], 'no internal words on the screen')
        self.assertTrue(out['fallback'])
        self.assertTrue(out['hiddenWhenNotShown'])

    def test_the_manifest_loads_it_in_the_top_page_only(self):
        manifest = json.loads((EXTENSION / 'manifest.json').read_text(encoding='utf-8'))
        scripts = [s for s in manifest['content_scripts'] if 'update-notice.js' in s['js']]
        self.assertEqual(len(scripts), 1)
        self.assertIs(scripts[0]['all_frames'], False)
        self.assertNotIn('world', scripts[0])        # the extension's own world: the page cannot reach it


class Documented(unittest.TestCase):
    def test_documented(self):
        readme = (MODULE / 'README.md').read_text(encoding='utf-8')
        guide = (ROOT / 'docs/guides/thin-clients.md').read_text(encoding='utf-8')
        decisions = (ROOT / 'docs/decisions.md').read_text(encoding='utf-8')
        self.assertIn('`update.remind_hours`', readme)
        self.assertIn('`update.remind_hours`', guide)
        self.assertIn('P258 (owner, 15 December 2026)', decisions)
        for code in ('no-update', 'busy', 'signed-in'):
            self.assertIn(f'`{code}`', guide)


if __name__ == '__main__':
    unittest.main()
