"""P422 (owner, 1 January 2027): unlocking the thin client's lock with the two characters the company phone app shows.

The lock draws the field on its own page only while thinclient-profile-ctl's phone-offered says unlock and listening
(that answer holds our switch phone_signin.unlock, with sign_in, and the server's unlock); otherwise exactly today's
page. It asks profile-ctl's phone requests (tcphone.Phone: phone-offered, phone-window, phone-typed, phone-result,
phone-end, phone-qr) as the sign-in page's part does; while the passkey page is open the helper is told (phone-qr). The lock service runs the sign-in service's computer-unlock flow
itself (tclock.code_unlock), only after both characters were typed, in a cookie jar in memory, asks "who am I", ends
that login at once at the sign-in service (its invalidation flow, also after an error or a time-out) and compares the
person exactly as after a passkey (tclock.same_person). Its requests take the lock browser's way (no proxy, the hosts
file, so the sign-in gate). Every doubt about who it is keeps it locked: the only unlock stays _unlock, only for the
same person; when only the end of that login failed (tried twice), the same person goes on all the same. The desk
opens only once the ERP accepted "unlocked" (phone-result's told "accepted"); otherwise it stays locked. F, N and the note are in no address, no file, no command line and no log. "Show QR" (today's Unlock)
stands for everybody. The service and its library are imported for
real; the helper, the sign-in service, sway and Chromium are faked (test_thinclient_lock's fakes). Written with AI
assistance (Claude).
"""
import builtins
import json
import os
import socket
import subprocess
import sys
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_lock as base  # noqa: E402  (its fakes; imported as a module, so its tests run once, there)

tclock, lockd = base.tclock, base.lockd
import tcphone  # noqa: E402  (the helper's own reading of the server's answer)
ORIGIN = 'https://sso.example.org'
EXECUTOR = ORIGIN + '/api/v3/flows/executor/computer-unlock/'
END = ORIGIN + '/api/v3/flows/executor/default-invalidation-flow/'
WHO = ORIGIN + '/api/v3/core/users/me/'
DESK_HOST = 'desk.example.com'
F = '0123456789abcdef0123456789abcdef'
NOTE = 'note-' + 'x' * 40
N = '00112233aabbccdd'
ME = {'user': {'pk': 7, 'email': 'asha@example.org'}}


def fragment(url):
    return urllib.parse.parse_qs(url.split('#', 1)[1])


class PhoneSystem(base.FakeSystem):
    """The fake system with the root helper (part A) and the sign-in flow."""

    def __init__(self):
        super().__init__()
        self.offered = {'sign_in': True, 'unlock': True, 'listening': True}
        self.window = {}
        self.typed = {'result': 'note', 'note': NOTE, 'number': N}
        self.results = []
        self.calls = []
        self.flow = ('signed_in', 'authentik_session=s1')
        self.flow_asked = []
        self.ended = True
        self.me = None
        self.note_answer = 'not asked'
        # phone-result's told and told_end after "unlocked" (the ERP accepted it, unless a test says otherwise)
        self.told = {'state': 'none', 'told': 'accepted', 'told_end': 'unlocked'}

    def phone(self, verb, args=None, seconds=None):
        self.calls.append((verb, dict(args or {})))
        if verb == 'phone-offered':
            return dict(self.offered)
        if verb == 'phone-window':
            return dict(self.window)
        if verb == 'phone-typed':
            return dict(self.typed)
        if verb == 'phone-result':
            return dict(self.results.pop(0)) if self.results else dict(self.told)
        return {}

    def verbs(self):
        return [v for v, _ in self.calls]

    def code_unlock(self, origin, characters, ask_note):
        # the fake sign-in service of this run gives F; "who am I" and the end belong to tclock.code_unlock (FlowTest)
        self.flow_asked.append((origin, characters))
        self.note_answer = ask_note(F)
        if isinstance(self.flow, Exception):
            raise self.flow
        outcome, _cookie = self.flow
        return outcome, (self.me if outcome == 'signed_in' else None), self.ended


class LockPhoneTest(unittest.TestCase):
    def setUp(self):
        self.said = []
        patch = mock.patch.object(tclock, 'log', self.said.append)
        patch.start()
        self.addCleanup(patch.stop)
        self.fresh()

    def fresh(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = tmp.name + '/locked'
        self.now = [1000.0]
        self.system = PhoneSystem()
        self.s = dict(tclock.DEFAULTS)
        self.locker = lockd.Locker(self.system, clock=lambda: self.now[0], settings=lambda: dict(self.s),
                                   state=self.state)
        self.locker.pause = lambda seconds: self.now.__setitem__(0, self.now[0] + seconds)

    def tick(self, seconds=1.0):
        self.now[0] += seconds
        self.locker.cover_round()
        lockd.Locker.tick(self.locker)

    def lock(self):
        self.locker.set_name('asha@example.org', 'Asha Rao')
        self.assertEqual(self.locker.now(), {'locked': True})
        self.system.cdp.page('T1', self.system.started_urls[0], created=True)
        self.system.views_ = [{'id': 9, 'pid': 4242, 'focused': True, 'fullscreen': True}]
        self.tick()

    def pages(self):
        return [p['url'] for m, p in self.system.cdp.sent if m == 'Target.createTarget']

    def open_field(self, seconds=14):
        self.system.window = {'show': True, 'seconds_left': seconds, 'place': 'locked'}
        self.tick()
        self.assertEqual(fragment(self.pages()[-1])['c'], [str(seconds)])
        return self.locker.main

    def type_code(self, characters='K7'):
        main = self.locker.main
        url = (self.pages() or self.system.started_urls)[-1] + '&k=' + characters
        self.system.cdp.page(main, url)
        self.tick()

    def assert_still_locked(self):
        self.assertTrue(self.locker.locked)
        self.assertEqual(self.system.stopped, 0)
        self.assertNotIn('mode default; workspace desk', self.system.sway_cmds)
        self.assertEqual(tclock.locked_pid(self.state), 4242)

    # ---------- off: exactly today ----------

    def test_switch_off_is_exactly_todays_page_and_asks_for_no_field(self):
        # phone_signin.unlock off (or sign_in off): profile-ctl's phone-offered says unlock false from its settings
        for offered in ({'sign_in': True, 'unlock': False, 'listening': True},
                        {'sign_in': False, 'unlock': False, 'listening': False}):
            self.fresh()
            self.system.offered = offered
            self.lock()
            self.system.window = {'show': True, 'seconds_left': 14, 'place': 'locked'}
            for _ in range(3):
                self.tick()
            self.assertEqual(set(self.system.verbs()), {'phone-offered'})
            self.assertEqual(self.system.started_urls[0], tclock.page_url('locked', 'Asha', base.SIGNIN))
            self.assertEqual(self.pages(), [])

    def test_the_old_lock_switch_is_not_read(self):
        # lock.phone_unlock is retired (tcsettings.RETIRED): the lock's own settings carry no switch for this
        self.assertNotIn('phone_unlock', tclock.DEFAULTS)
        source = (base.RFS / 'usr/local/sbin/thinclient-lock').read_text(encoding='utf-8')
        self.assertNotIn("'phone_unlock'", source)

    def test_server_off_or_unknown_is_todays_page(self):
        for offered in ({'sign_in': True, 'unlock': False, 'listening': True},
                        {'sign_in': True, 'unlock': True, 'listening': False}, {'unlock': True},
                        {'unknown': True, 'listening': False}, {}):
            self.fresh()
            self.system.offered = offered
            self.lock()
            self.system.window = {'show': True, 'seconds_left': 14, 'place': 'locked'}
            self.tick()
            self.assertEqual(self.system.started_urls[0], tclock.page_url('locked', 'Asha', base.SIGNIN), offered)
            self.assertNotIn('phone-window', self.system.verbs())

    def test_a_radio_that_comes_back_brings_the_line_back_at_rest(self):
        # 1 January 2027: no working or switched-on Bluetooth: today's lock page; when it comes back, the line too
        self.system.offered = {'sign_in': True, 'unlock': True, 'listening': False}
        self.lock()
        self.assertNotIn('i', fragment(self.system.started_urls[0]))
        self.system.offered = {'sign_in': True, 'unlock': True, 'listening': True}
        for _ in range(lockd.PHONE_OFFERED_SECONDS):
            self.tick()
        self.assertEqual(fragment(self.pages()[-1])['i'], ['Initiate login on your phone'])
        self.system.offered = {'sign_in': True, 'unlock': True, 'listening': False}
        for _ in range(lockd.PHONE_OFFERED_SECONDS):
            self.tick()
        self.assertNotIn('i', fragment(self.pages()[-1]))
        self.assertEqual(fragment(self.pages()[-1])['b'], ['Unlock'])

    def test_the_radio_going_never_takes_the_passkey_page_away(self):
        self.lock()
        self.system.cdp.page(self.locker.main, base.SIGNIN)     # Show QR pressed: the passkey page
        self.tick()
        self.system.offered = {'sign_in': True, 'unlock': True, 'listening': False}
        for _ in range(2 * lockd.PHONE_OFFERED_SECONDS):
            self.tick()
        self.assertEqual(self.pages(), [])
        self.assertIsNotNone(self.locker.away_since)

    # ---------- on ----------

    def test_on_the_page_has_the_line_and_show_qr_from_the_start(self):
        self.lock()
        q = fragment(self.system.started_urls[0])
        self.assertEqual(q['i'], ['Initiate login on your phone'])
        self.assertEqual(q['b'], ['Show QR'])
        self.assertEqual(q['u'], [base.SIGNIN])           # Show QR opens today's passkey page, for everybody
        self.assertNotIn('c', q)
        self.assertEqual(self.system.calls[0], ('phone-offered', {'wait': True}))   # at the lock: asked now if needed

    def test_the_field_opens_while_a_start_is_heard_and_goes_again(self):
        self.lock()
        self.open_field(14)
        self.assertIn(('phone-window', {}), self.system.calls)
        self.system.window = {'show': False, 'seconds_left': 0, 'place': ''}
        self.tick()
        q = fragment(self.pages()[-1])
        self.assertNotIn('c', q)
        self.assertEqual(q['i'], ['Initiate login on your phone'])

    def test_a_window_for_another_place_or_without_show_opens_no_field(self):
        self.lock()
        for window in ({'show': True, 'seconds_left': 14, 'place': 'out'},
                       {'show': False, 'seconds_left': 14, 'place': 'locked'}, {'seconds_left': 14},
                       {'show': True, 'seconds_left': 99, 'place': 'locked'}):
            self.system.window = window
            self.tick()
            self.assertEqual(self.pages(), [], window)

    def test_the_window_is_asked_at_most_once_a_second_at_rest(self):
        self.lock()
        asked = self.system.verbs().count('phone-window')
        for _ in range(6):
            self.tick(0.5)
        self.assertLessEqual(self.system.verbs().count('phone-window') - asked, 3)

    # ---------- the line: plain text, a button only while the PC keeps quiet ----------

    def test_at_rest_the_line_is_plain_text(self):
        self.lock()
        self.system.window = {'show': False, 'seconds_left': 0, 'place': '', 'quiet': False}
        self.tick()
        self.assertNotIn('q', fragment(self.system.started_urls[0]))
        self.assertEqual(self.pages(), [])              # nothing to draw again
        self.assertFalse(self.locker.phone_quiet)

    def test_while_quiet_the_line_is_a_button_and_a_press_ends_the_quiet(self):
        self.lock()
        self.system.window = {'show': False, 'seconds_left': 0, 'place': '', 'quiet': True}
        self.tick()
        q = fragment(self.pages()[-1])
        self.assertEqual(q['q'], ['1'])
        self.assertEqual(q['i'], ['Initiate login on your phone'])     # the same words
        self.assertNotIn('c', q)
        self.system.window = {'show': False, 'seconds_left': 0, 'place': '', 'quiet': False}
        main = self.locker.main
        self.system.cdp.page(main, self.pages()[-1] + '&z=1')          # the press
        self.tick()
        self.assertIn(('phone-wake', {}), self.system.calls)
        self.assertNotIn('q', fragment(self.pages()[-1]))              # plain text again
        self.assert_still_locked()

    def test_a_press_while_not_quiet_asks_nothing(self):
        self.lock()
        self.system.cdp.page(self.locker.main, self.system.started_urls[0] + '&z=1')
        self.tick()
        self.assertNotIn('phone-wake', self.system.verbs())
        self.assert_still_locked()

    def test_the_quiet_ending_by_itself_makes_the_line_plain_text(self):
        self.lock()
        self.system.window = {'show': False, 'seconds_left': 0, 'place': '', 'quiet': True}
        self.tick()
        self.system.window = {'show': False, 'seconds_left': 0, 'place': '', 'quiet': False}
        self.tick()
        self.assertNotIn('q', fragment(self.pages()[-1]))
        self.assertNotIn('phone-wake', self.system.verbs())

    def test_the_page_address_gives_the_button_only_at_rest(self):
        url = tclock.page_url('locked', 'Asha', base.SIGNIN, {'quiet': True})
        self.assertEqual(fragment(url)['q'], ['1'])
        for view in ({'quiet': True, 'seconds': 14}, {'quiet': True, 'busy': True}, {}, {'quiet': 'yes'}):
            self.assertNotIn('q', fragment(tclock.page_url('locked', 'Asha', base.SIGNIN, view)), view)
        self.assertNotIn('q', fragment(tclock.page_url('locked', 'Asha', base.SIGNIN, None)))
        self.assertTrue(tclock.woken_in(url + '&z=1'))
        for other in (url, url + '&z=2', url + '&z=1&z=1', 'https://elsewhere.example.org/#z=1', None):
            self.assertFalse(tclock.woken_in(other), other)

    def test_the_lock_page_has_the_button_hidden_and_reachable_by_keys(self):
        page = (base.RFS / 'usr/share/thinclient/pages/lock.html').read_text(encoding='utf-8')
        self.assertIn('<button class="wake" id="wake" type="button" hidden></button>', page)
        self.assertIn('<p id="line" hidden></p>', page)                 # the line itself is never a control
        self.assertIn("if (!open && q.get('y') !== '1' && q.get('q') === '1') {", page)
        self.assertIn("location.replace('#' + location.hash.slice(1) + '&z=1');", page)
        self.assertIn("if (e.target === wake && !wake.hidden && (e.key === 'Enter' || e.key === ' ')) return;", page)
        self.assertIn("if (e.key === 'Tab' && !wake.hidden) return;", page)

    def test_the_right_code_of_the_signed_in_person_unlocks(self):
        self.system.me = ME
        self.lock()
        self.open_field()
        self.type_code('K7')
        self.assertFalse(self.locker.locked)
        self.assertEqual(self.system.flow_asked, [(ORIGIN, 'K7')])     # the sign-in service's origin, never the Desk
        self.assertIn(('phone-typed', {'characters': 'K7', 'browser': F}), self.system.calls)
        self.assertIn(('phone-end', {'end': 'unlocked'}), self.system.calls)
        self.assertEqual(self.system.sway_cmds[-1], 'mode default; workspace desk')
        self.assertIsNone(tclock.locked_pid(self.state))

    # ---------- the desk opens only once the ERP accepted "unlocked" (contract draft 6, changes 15 and 16) ----------

    def typed_while(self, told):
        self.system.me = ME
        self.system.told = told
        self.lock()
        self.open_field()
        self.type_code('K7')
        self.assertIn(('phone-end', {'end': 'unlocked'}), self.system.calls)
        # as the real helper answers from now on: no field while its sign-in runs, and the start's 14 s are over
        # before the 35 s are (tcphone.Phone.window); a field kept open here would only stand for a new start
        self.system.window = {'show': False, 'seconds_left': 0, 'place': '', 'quiet': False}

    def assert_not_signed_in(self):
        self.assert_still_locked()
        self.assertEqual(fragment(self.pages()[-1])['w'], ['Not signed in. Start again on your phone.'])
        self.assertIn('lock: the ERP did not accept the code unlock; still locked', self.said)
        self.assertIsNone(self.locker.phone_accept_since)

    def test_accepted_after_5_seconds_opens_the_desk(self):
        self.typed_while({'state': 'none', 'told': 'telling', 'told_end': 'unlocked'})
        for _ in range(5):
            self.assert_still_locked()
            self.assertEqual(fragment(self.pages()[-1])['y'], ['1'])     # the bar meanwhile
            self.tick()
        self.system.told = {'state': 'none', 'told': 'accepted', 'told_end': 'unlocked'}
        self.tick()
        self.assertFalse(self.locker.locked)
        self.assertEqual(self.system.sway_cmds[-1], 'mode default; workspace desk')
        self.assertIn('lock: the ERP accepted the code unlock', self.said)

    def test_accepted_false_stays_locked(self):
        # the server's exact {"state": "ended", "accepted": false}, read by the real helper, then told to the lock
        phone = tcphone.Phone(None, lambda: 'locked')
        phone.signin = {'start': tcphone.Start(b'\x01' * 8, 'r', 0.0), 'note': None, 'since': 0.0, 'failed': False,
                        'ended': False}
        phone.spawn = lambda call: call()
        phone.asker = mock.Mock()
        phone.asker.state.return_value = tcphone.read_state(
            200, json.dumps({'message': {'ok': True, 'state': 'ended', 'accepted': False}}).encode())
        phone.log = lambda line: None
        phone.end('unlocked')
        told = phone.result()
        self.assertEqual(told, {'state': 'none', 'told': 'not_accepted', 'told_end': 'unlocked'})
        self.typed_while(told)
        self.assert_not_signed_in()

    def test_not_available_for_30_seconds_stays_locked(self):
        # the helper tells "unlocked" again once a second for 30 s, then says not_accepted
        self.typed_while({'state': 'none', 'told': 'telling', 'told_end': 'unlocked'})
        for _ in range(30):
            self.tick()
            self.assert_still_locked()
        self.system.told = {'state': 'none', 'told': 'not_accepted', 'told_end': 'unlocked'}
        self.tick()
        self.assert_not_signed_in()

    def test_an_older_servers_answer_without_accepted_stays_locked(self):
        # an ok answer without the field is not_accepted in the helper (DeskSide's test); no word at all here
        self.typed_while({'state': 'none'})
        for _ in range(lockd.PHONE_ACCEPT_SECONDS - 1):
            self.tick()
            self.assert_still_locked()
        self.tick()
        self.tick()
        self.assert_not_signed_in()
        self.assertGreater(lockd.PHONE_ACCEPT_SECONDS, 30)     # the helper's 30 s, and a little

    def test_another_ends_word_never_opens_the_desk(self):
        self.typed_while({'state': 'none', 'told': 'accepted', 'told_end': 'signed_in'})
        for _ in range(lockd.PHONE_ACCEPT_SECONDS + 1):
            self.tick()
        self.assert_not_signed_in()

    def test_the_helper_is_asked_at_most_once_a_second_meanwhile(self):
        self.typed_while({'state': 'none', 'told': 'telling', 'told_end': 'unlocked'})
        asked = self.system.verbs().count('phone-result')
        for _ in range(6):
            self.tick(0.5)
        self.assertLessEqual(self.system.verbs().count('phone-result') - asked, 3)

    def test_no_code_path_opens_the_desk_before_accepted(self):
        source = (base.RFS / 'usr/local/sbin/thinclient-lock').read_text(encoding='utf-8')
        calls = [i for i in range(len(source)) if source.startswith('self._unlock()', i)]
        self.assertEqual(len(calls), 2)                  # the passkey's _verify and the code's _phone_accept
        verify = source[source.index('    def _verify('):]
        accept = source[source.index('    def _phone_accept('):source.index('    def _phone_typed(')]
        self.assertIn('self._unlock()', verify[:verify.index('\n    def ', 10)])
        self.assertLess(accept.index("if told == 'accepted':"), accept.index('self._unlock()'))
        finish = source[source.index('    def _phone_finish('):source.index('    def _note_account(')]
        self.assertNotIn('self._unlock()', finish)
        self.assertLess(finish.index("self._phone_end('unlocked')"), finish.index('self._phone_accept()'))

    def test_the_note_after_wait_comes_from_state(self):
        self.system.me = ME
        self.system.typed = {'result': 'wait'}
        self.system.results = [{'state': 'waiting'}, {'state': 'note', 'note': NOTE, 'number': N}]
        self.lock()
        self.open_field()
        self.type_code()
        self.assertEqual(self.system.note_answer, {'note': NOTE, 'number': N})
        self.assertFalse(self.locker.locked)

    def test_a_note_that_never_comes_is_a_failure(self):
        self.system.me = ME
        self.system.typed = {'result': 'wait'}
        self.system.results = [{'state': 'waiting'}] * 100
        self.lock()
        self.open_field()
        self.type_code()
        self.assertIsNone(self.system.note_answer)
        self.assertLessEqual(self.system.verbs().count('phone-result'), lockd.PHONE_NOTE_SECONDS + 1)

    def test_a_result_that_ended_or_failed_is_no_note(self):
        for last in ({'state': 'ended'}, {'state': 'failed'}, {'state': 'none'}, {}):
            self.fresh()
            self.system.me = ME
            self.system.typed = {'result': 'wait'}
            self.system.results = [{'state': 'waiting'}, last]
            self.lock()
            self.open_field()
            self.type_code()
            self.assertIsNone(self.system.note_answer, last)   # tclock.computer_unlock then posts nothing (FlowTest)

    def test_a_refusal_of_the_typed_code_comes_as_its_code(self):
        for code in ('wrong_code', 'too_late', 'busy', 'failed'):
            self.fresh()
            self.system.typed = {'result': code}
            self.lock()
            self.open_field()
            self.type_code()
            self.assertEqual(self.system.note_answer, {'code': code})

    def test_no_typing_while_the_field_is_shut(self):
        self.lock()
        self.type_code('K7')                        # no field open: the characters count for nothing
        self.assertEqual(self.system.flow_asked, [])
        self.assertTrue(self.locker.locked)

    def test_no_field_while_the_qr_passkey_page_is_open(self):
        self.lock()
        self.system.cdp.page(self.locker.main, base.SIGNIN)     # Show QR pressed: the passkey page
        self.tick()
        self.assertIn(('phone-qr', {'on': True}), self.system.calls)      # the helper opens no field meanwhile
        asked = len(self.system.calls)
        self.system.window = {'show': True, 'seconds_left': 14, 'place': 'locked'}
        self.tick()
        self.tick()
        self.assertNotIn('phone-window', [v for v, _ in self.system.calls[asked:]])
        self.assertEqual(self.pages(), [])

    def test_the_helper_hears_when_the_passkey_page_is_gone(self):
        self.lock()
        self.system.cdp.page(self.locker.main, base.SIGNIN)
        self.tick()
        self.tick(self.s['unlock_seconds'] + 1)          # not finished in time: the lock page again
        self.assertEqual(self.system.calls.count(('phone-qr', {'on': True})), 1)
        self.assertIn(('phone-qr', {'on': False}), self.system.calls)
        self.assertFalse(self.locker.phone_qr)

    def test_no_qr_told_while_the_way_is_off(self):
        self.system.offered = {'sign_in': True, 'unlock': False, 'listening': True}
        self.lock()
        self.system.cdp.page(self.locker.main, base.SIGNIN)
        self.tick()
        self.assertNotIn('phone-qr', self.system.verbs())

    # ---------- a failure never unlocks ----------

    def check_failure(self, say=None, other=False):
        self.lock()
        self.open_field()
        self.type_code()
        self.assert_still_locked()
        self.assertIn(('phone-end', {'end': 'failed'}), self.system.calls)
        self.assertNotIn(('phone-end', {'end': 'unlocked'}), self.system.calls)
        q = fragment(self.pages()[-1])
        if other:
            self.assertEqual(q['t'], ['Only Asha can unlock this screen. To use this PC now, restart it.'])
        else:
            self.assertEqual(q['w'], [tclock.PHONE_TEXTS[say]])
        self.assertNotIn('c', q)

    def test_a_wrong_code(self):
        self.system.typed = {'result': 'wrong_code'}
        self.system.flow = ('wrong_code', '')
        self.check_failure('wrong')

    def test_the_flow_refused(self):
        self.system.flow = ('failed', '')
        self.check_failure('failed')

    def test_the_flow_raised(self):
        self.system.flow = OSError('network')
        self.check_failure('failed')

    def test_who_am_i_gave_no_answer(self):
        self.system.me = None
        self.check_failure('failed')

    def test_another_person(self):
        self.system.me = {'user': {'pk': 8, 'email': 'ravi@example.org'}}
        self.check_failure(other=True)

    def test_an_administrator_acting_as_someone_else(self):
        self.system.me = dict(ME, original={'pk': 1})
        self.check_failure(other=True)

    def test_another_account_with_the_same_address(self):
        self.locker.accounts['s1'] = 7
        self.system.cur = {'user': 'asha@example.org', 'profile': 'work', 'session_id': 's1'}
        self.system.me = {'user': {'pk': 9, 'email': 'asha@example.org'}}
        self.check_failure(other=True)

    def test_the_same_person_is_unlocked_when_only_the_end_of_the_login_failed(self):
        # contract side, 1 January 2027: the person is proven and the jar is emptied; tclock.end_signin tried twice
        for ended in (False, None, 'yes', 1):
            with self.subTest(ended=ended):
                self.fresh()
                self.said.clear()                    # each run's own log lines (fresh keeps setUp's list)
                self.system.me, self.system.ended = ME, ended
                self.lock()
                self.open_field()
                self.type_code()
                self.assertFalse(self.locker.locked)
                self.assertIn(('phone-end', {'end': 'unlocked'}), self.system.calls)
                line = [x for x in self.said if 'could not be ended' in x]
                self.assertEqual(line, ['lock: the code sign-in could not be ended at the sign-in service (tried '
                                        'twice); going on all the same, the jar is emptied'])

    def test_a_failed_end_never_helps_a_doubt_about_who(self):
        for me in ({'user': {'pk': 8, 'email': 'ravi@example.org'}}, dict(ME, original={'pk': 1})):
            with self.subTest(me=me):
                self.fresh()
                self.system.me, self.system.ended = me, False
                self.check_failure(other=True)
        self.fresh()
        self.system.me, self.system.ended = None, False
        self.check_failure('failed')

    def test_f_comes_from_this_run_never_from_the_helper_or_the_page(self):
        self.system.me = ME
        self.lock()
        self.system.window = {'show': True, 'seconds_left': 14, 'place': 'locked', 'browser': 'f' * 32,
                              'note': NOTE, 'number': N}
        self.tick()
        self.type_code('K7')
        typed = [a for v, a in self.system.calls if v == 'phone-typed']
        self.assertEqual(typed, [{'characters': 'K7', 'browser': F}])
        self.assertNotIn('f' * 32, ' '.join(self.pages()))

    def test_a_late_outcome_after_the_lock_went_is_never_taken(self):
        self.system.me = ME
        held = []
        self.locker.spawn = held.append             # the flow's thread has not come back yet
        self.lock()
        self.open_field()
        self.type_code()
        self.assertEqual(len(held), 1)
        self.locker.reset()                          # the lock was let go meanwhile (the session ended)
        held[0]()
        self.assertIsNone(self.locker.phone_done)

    def test_the_only_unlock_is_unlock(self):
        # every outcome goes through _phone_finish; only the same person reaches _phone_accept, whose _unlock waits
        # for the ERP's accepted (test_no_code_path_opens_the_desk_before_accepted); _phone_finish never unlocks
        source = (base.RFS / 'usr/local/sbin/thinclient-lock').read_text(encoding='utf-8')
        finish = source[source.index('    def _phone_finish'):source.index('    def _note_account')]
        self.assertEqual(finish.count('self._unlock()'), 0)
        same = "if outcome == 'signed_in' and tclock.same_person(self.user, me, known):"
        self.assertIn(same, finish)
        self.assertEqual(finish.count("self._phone_end('unlocked')"), 1)
        self.assertEqual(finish.count('self._phone_accept()'), 1)
        self.assertLess(finish.index(same), finish.index("self._phone_end('unlocked')"))
        self.assertLess(finish.index('self._phone_accept()'), finish.index("self._phone_end('failed')"))
        # _phone_accept runs only while phone_accept_since is set, and only this same-person branch sets it
        self.assertEqual(source.count('self.phone_accept_since = self.clock()'), 1)
        self.assertLess(finish.index(same), finish.index('self.phone_accept_since = self.clock()'))
        self.assertLess(finish.index('self.phone_accept_since = self.clock()'),
                        finish.index("self._phone_end('failed')"))
        run = source[source.index('    def _phone_run'):source.index('    def _phone_finish')]
        self.assertNotIn('self._unlock', run)            # (code_unlock, the sign-in flow, is not the unlock)
        self.assertNotIn('sway', run)

    # ---------- N and the note ----------

    def test_no_n_or_note_in_any_address_or_log(self):
        self.system.me = ME
        self.lock()
        self.open_field()
        self.type_code()
        everything = ' '.join(self.system.started_urls + self.pages() + self.said)
        for secret in (N, NOTE, F):
            self.assertNotIn(secret, everything)
        self.assertNotIn('K7', ' '.join(self.said))


class Jar(list):
    """A cookie jar as the code reads it (iterable cookies, clear); the real one is http.cookiejar.CookieJar."""


class FlowTest(unittest.TestCase):
    """tclock.computer_unlock and tclock.code_unlock against a fake sign-in service."""

    class Opener:
        def __init__(self, answers):
            self.answers, self.requests = list(answers), []

        def open(self, request, timeout=None):
            self.requests.append(request)
            status, body = self.answers.pop(0) if self.answers else (599, {})
            if isinstance(status, BaseException):
                raise status
            if status != 200:
                raise urllib.error.HTTPError(request.full_url, status, 'no', {}, None)

            class Answer(base._Ok):
                def read(self, n):
                    return json.dumps(body).encode()
            return Answer()

    class Cookie:
        def __init__(self, name, value, domain='sso.example.org'):
            self.name, self.value, self.domain = name, value, domain

    def prompt(self, browser=F):
        return {'component': 'ak-stage-prompt', 'fields': [{'field_key': 'browser', 'initial_value': browser},
                                                          {'field_key': 'note'}, {'field_key': 'number'}]}

    def jar(self):
        return Jar([self.Cookie('authentik_session', 'abc'), self.Cookie('authentik_csrf', 'c1')])

    def run_flow(self, answers, note=None, characters='k7'):
        opener = self.Opener(answers)
        asked = []

        def ask(browser):
            asked.append(browser)
            return {'note': NOTE, 'number': N} if note is None else note
        outcome = tclock.computer_unlock(ORIGIN, characters, ask, opener, self.jar())
        return outcome, opener.requests, asked

    def test_signed_in_the_body_holds_n_and_the_note_never_the_address(self):
        outcome, requests, asked = self.run_flow([(200, self.prompt()),
                                                  (200, {'component': 'xak-flow-redirect', 'to': '/x'})])
        self.assertEqual(outcome, ('signed_in', 'authentik_session=abc; authentik_csrf=c1'))
        self.assertEqual(asked, [F])
        first, last = requests
        self.assertEqual((first.get_method(), first.full_url, first.data), ('GET', EXECUTOR, None))
        self.assertEqual((last.get_method(), last.full_url), ('POST', EXECUTOR))
        self.assertEqual(json.loads(last.data), {'component': 'ak-stage-prompt', 'browser': F, 'note': NOTE,
                                                 'number': N})
        # the headers of one place (tclock.FLOW_HEADERS, FLOW_POST_HEADERS): JSON, no Referer, no Origin, no CSRF token
        self.assertEqual(last.get_header('Content-type'), 'application/json')
        self.assertEqual(last.get_header('Accept'), 'application/json')
        for r in requests:
            names = {name.lower() for name, _ in r.header_items()}
            self.assertFalse(names & {'referer', 'origin', 'x-authentik-csrf', 'cookie'}, names)
        for r in requests:
            self.assertNotIn(N, r.full_url)
            self.assertNotIn(NOTE, r.full_url)
            self.assertNotIn('?', r.full_url)

    def test_the_characters_are_checked_before_anything_is_asked(self):
        for bad in ('', 'K', 'KKK', 'I1', 'L0', 'O2', '1A', 'k!'):
            outcome, requests, asked = self.run_flow([], characters=bad)
            self.assertEqual(outcome, ('failed', ''), bad)
            self.assertEqual(requests, [])
        self.assertEqual(tclock.code_chars('k7'), 'K7')

    def test_anything_else_is_not_signed_in(self):
        redirect = (200, {'component': 'xak-flow-redirect'})
        cases = [
            [(200, {'component': 'ak-stage-access-denied'})],
            [(200, self.prompt('not-hex'))],
            [(500, {})],
            [(302, {})],
            [(200, self.prompt()), (200, {'component': 'ak-stage-access-denied'})],
            [(200, self.prompt()), (200, self.prompt())],
            [(200, self.prompt()), (403, {})],
        ]
        for answers in cases:
            outcome, _, _ = self.run_flow(answers)
            self.assertEqual(outcome, ('failed', ''), answers)
        for note in ({'code': 'too_late'}, {'note': '', 'number': N}, {'note': NOTE, 'number': 'XYZ'},
                     {'note': 'x' * 1001, 'number': N}, None, 'text'):
            answers = [(200, self.prompt()), redirect]
            outcome, requests, _ = self.run_flow(answers, note=note if note is not None else 'none')
            self.assertEqual(outcome, ('failed', ''), note)
            self.assertEqual(len(requests), 1, note)    # no POST without a good note
        outcome, requests, _ = self.run_flow([(200, self.prompt())], note={'code': 'wrong_code'})
        self.assertEqual(outcome, ('wrong_code', ''))
        self.assertEqual(len(requests), 1)

    def test_a_csrf_token_is_sent_only_when_the_one_place_names_its_header(self):
        with mock.patch.object(tclock, 'FLOW_CSRF_HEADER', 'X-authentik-CSRF'):
            _, requests, _ = self.run_flow([(200, self.prompt()), (200, {'component': 'xak-flow-redirect'})])
        self.assertEqual(requests[-1].get_header('X-authentik-csrf'), 'c1')
        self.assertIsNone(requests[0].get_header('X-authentik-csrf'))

    def test_only_https_origins(self):
        for origin in ('http://sso.example.org', 'https://sso.example.org/path', ''):
            opener = self.Opener([])
            self.assertEqual(tclock.computer_unlock(origin, 'K7', lambda b: {}, opener, Jar()), ('failed', ''))
            self.assertEqual(tclock.code_unlock(origin, 'K7', lambda b: {}, opener=opener, jar=Jar()),
                             ('failed', None, True))
            self.assertEqual(opener.requests, [])

    # ---------- the whole run: "who am I", then the end of that login (conditions of 1 January 2027) ----------

    def unlock(self, answers, ask=None, jar=None):
        opener = self.Opener(answers)
        jar = self.jar() if jar is None else jar
        seen = []

        def note(browser):
            seen.append(browser)
            return {'note': NOTE, 'number': N} if ask is None else ask(browser)
        out = tclock.code_unlock(ORIGIN, 'K7', note, opener=opener, jar=jar)
        return out, [(r.get_method(), r.full_url) for r in opener.requests], jar, seen, opener.requests

    def signed_in(self):
        return [(200, self.prompt()), (200, {'component': 'xak-flow-redirect', 'to': '/'}), (200, ME)]

    def test_the_login_is_ended_right_after_who_am_i(self):
        out, calls, jar, seen, requests = self.unlock(self.signed_in() + [(200, {'component': 'xak-flow-redirect'}),
                                                                          (403, {})])
        self.assertEqual(out, ('signed_in', ME, True))
        self.assertEqual(calls, [('GET', EXECUTOR), ('POST', EXECUTOR), ('GET', WHO), ('GET', END), ('GET', WHO)])
        self.assertEqual(seen, [F])                 # F of this very run's GET, and only it
        self.assertEqual(json.loads(requests[1].data)['browser'], F)
        self.assertEqual(requests[2].get_header('Cookie'), 'authentik_session=abc; authentik_csrf=c1')
        self.assertEqual(list(jar), [])             # the jar is emptied at the end of the run

    def test_the_end_is_asked_also_after_an_error_a_refusal_or_a_time_out(self):
        cases = {
            'time-out of the POST': [(200, self.prompt()), (socket.timeout('timed out'), {})],
            'network gone': [(200, self.prompt()), (OSError('unreachable'), {})],
            'refused': [(200, self.prompt()), (200, {'component': 'ak-stage-access-denied'})],
            'who am I failed': [(200, self.prompt()), (200, {'component': 'xak-flow-redirect'}), (500, {})],
            'no prompt': [(200, {'component': 'ak-stage-access-denied'})],
        }
        for name, answers in cases.items():
            with self.subTest(name):
                out, calls, jar, _, _ = self.unlock(answers + [(200, {}), (403, {})])
                self.assertIn(('GET', END), calls)
                self.assertEqual(calls[-2:], [('GET', END), ('GET', WHO)])
                self.assertEqual(list(jar), [])
                if name != 'who am I failed':
                    self.assertEqual(out[:2], ('failed', None))

    def test_the_end_is_asked_also_when_the_helper_fails_or_the_code_is_wrong(self):
        def boom(browser):
            raise RuntimeError('helper')
        for ask in (boom, lambda b: {'code': 'wrong_code'}, lambda b: None):
            out, calls, _, _, _ = self.unlock([(200, self.prompt()), (200, {}), (403, {})], ask=ask)
            self.assertEqual(calls[-2:], [('GET', END), ('GET', WHO)])
            self.assertNotEqual(out[0], 'signed_in')

    def test_the_end_is_asked_also_when_something_unforeseen_is_raised(self):
        opener = self.Opener([(200, self.prompt()), (RuntimeError('bug'), {}), (200, {}), (403, {})])
        jar = self.jar()
        with self.assertRaises(RuntimeError):       # thinclient-lock's _phone_run turns it into "still locked"
            tclock.code_unlock(ORIGIN, 'K7', lambda b: {'note': NOTE, 'number': N}, opener=opener, jar=jar)
        self.assertEqual([r.full_url for r in opener.requests][-2:], [END, WHO])
        self.assertEqual(list(jar), [])

    def test_ended_only_when_the_service_then_says_nobody(self):
        twice = [(200, {}), (200, ME)]                  # the second try does not take either
        cases = [(((200, {}), (403, {})), True), (((200, {}), (401, {})), True),
                 (((200, {}), (200, ME), *twice), False), (((500, {}), (200, ME), *twice), False),
                 (((200, {}), (OSError('gone'), {}), *twice), False), (((200, {}), (500, {}), *twice), False)]
        for after, ended in cases:
            with self.subTest(after=after):
                out, calls, jar, _, _ = self.unlock(self.signed_in() + list(after))
                self.assertEqual(out, ('signed_in', ME, ended))
                self.assertEqual(list(jar), [])

    def test_the_end_is_tried_once_more_and_no_more(self):
        # the first end did not take; the second does
        out, calls, jar, _, _ = self.unlock(self.signed_in() + [(500, {}), (200, ME), (200, {}), (403, {})])
        self.assertEqual(out, ('signed_in', ME, True))
        self.assertEqual(calls[3:], [('GET', END), ('GET', WHO), ('GET', END), ('GET', WHO)])
        self.assertEqual(list(jar), [])
        # neither takes: two tries, then the jar is emptied all the same
        out, calls, jar, _, _ = self.unlock(self.signed_in() + [(200, {}), (200, ME)] * 3)
        self.assertEqual(out, ('signed_in', ME, False))
        self.assertEqual(tclock.END_TRIES, 2)
        self.assertEqual(calls[3:], [('GET', END), ('GET', WHO)] * tclock.END_TRIES)
        self.assertEqual(list(jar), [])

    def test_nothing_to_end_when_the_service_gave_no_cookie(self):
        out, calls, _, _, _ = self.unlock([(200, {'component': 'ak-stage-access-denied'})], jar=Jar())
        self.assertEqual(out, ('failed', None, True))
        self.assertEqual(calls, [('GET', EXECUTOR)])

    def test_every_request_goes_to_the_sign_in_service_only(self):
        # never the Desk or the business system: no second computer session, nothing behind the lock is touched
        _, calls, _, _, requests = self.unlock(self.signed_in() + [(200, {}), (403, {})])
        for method, url in calls:
            self.assertTrue(url.startswith(ORIGIN + '/api/v3/'), url)
            self.assertNotIn(DESK_HOST, url)
            self.assertNotIn('?', url)
        self.assertEqual(urllib.parse.urlsplit(END).path, tclock.END_EXECUTOR)
        self.assertEqual(tclock.END_EXECUTOR, '/api/v3/flows/executor/default-invalidation-flow/')
        self.assertEqual(tclock.UNLOCK_EXECUTOR, '/api/v3/flows/executor/computer-unlock/')
        for r in requests:
            self.assertEqual(r.host, 'sso.example.org')     # by name: the hosts file sends it to the gate (P193)
            for secret in (N, NOTE, F):
                self.assertNotIn(secret, r.full_url)


class MemoryTest(unittest.TestCase):
    """F, N, the note and the jar stay in this process's memory (condition of 1 January 2027): no file, no log, no
    other process or command line."""

    def test_the_run_writes_no_file_starts_no_process_and_logs_nothing(self):
        said = []
        touched = []

        def refuse(name):
            def call(*args, **kwargs):
                touched.append(name)
                raise AssertionError(name)
            return call
        flow = FlowTest()
        opener = FlowTest.Opener([(200, flow.prompt()), (200, {'component': 'xak-flow-redirect'}), (200, ME),
                                  (200, {}), (403, {})])
        with mock.patch.object(builtins, 'open', refuse('open')), \
                mock.patch.object(subprocess, 'Popen', refuse('Popen')), \
                mock.patch.object(subprocess, 'run', refuse('run')), \
                mock.patch.object(os, 'system', refuse('system')), \
                mock.patch.object(os, 'write', refuse('write')), \
                mock.patch.object(tclock, 'log', said.append):
            out = tclock.code_unlock(ORIGIN, 'K7', lambda b: {'note': NOTE, 'number': N}, opener=opener,
                                     jar=flow.jar())
        self.assertEqual(out, ('signed_in', ME, True))
        self.assertEqual((touched, said), ([], []))

    def test_the_jar_is_in_memory_and_the_code_names_no_file_process_or_log(self):
        source = (base.RFS / 'usr/local/lib/thinclient/tclock.py').read_text(encoding='utf-8')
        part = source[source.index('def flow_opener('):source.index('# ---------- when ----------')]
        for word in ('subprocess', 'os.', 'log(', 'print(', 'FileCookieJar', 'MozillaCookieJar', 'LWPCookieJar',
                     'curl', 'openssl', 'tempfile'):
            self.assertNotIn(word, part, word)
        self.assertEqual(part.count('open('), part.count('opener.open('))    # only the sign-in service is opened
        self.assertIn('http.cookiejar.CookieJar()', part)
        lock = (base.RFS / 'usr/local/sbin/thinclient-lock').read_text(encoding='utf-8')
        run = lock[lock.index('    def _phone_typed'):lock.index('    def _note_account')]
        for word in ('subprocess', 'open(', 'Popen', 'os.'):
            self.assertNotIn(word, run, word)
        for line in [x for x in run.splitlines() if 'tclock.log(' in x]:
            self.assertNotRegex(line, r'\{(?!type\(exc\)\.__name__\})', line)   # no value but the error's kind

    def test_a_real_run_makes_its_own_jar_each_time(self):
        jars = []
        real = tclock.computer_unlock

        def spy(origin, characters, ask_note, opener, jar, timeout=10):
            jars.append(jar)
            return 'failed', ''
        with mock.patch.object(tclock, 'computer_unlock', spy), mock.patch.object(tclock, 'end_signin',
                                                                                  lambda *a, **k: True):
            tclock.code_unlock(ORIGIN, 'K7', lambda b: None)
            tclock.code_unlock(ORIGIN, 'K7', lambda b: None)
        self.assertIsNot(jars[0], jars[1])
        self.assertTrue(all(type(j).__name__ == 'CookieJar' for j in jars))
        self.assertIs(real, tclock.computer_unlock)


class RouteTest(unittest.TestCase):
    """The lock's requests leave through the same gate and address as the lock browser's passkey step (contract side,
    1 January 2027): no proxy for either, the sign-in host by name through the hosts file (P193)."""

    def test_the_opener_uses_no_proxy_whatever_the_environment_says(self):
        with mock.patch.dict(os.environ, {'https_proxy': 'http://proxy.example.com:3128',
                                          'HTTPS_PROXY': 'http://proxy.example.com:3128'}):
            opener = tclock.flow_opener(Jar())
            plain = urllib.request.build_opener()
        # urllib's own opener would take the environment's proxy (the check that the environment above counts) ...
        self.assertTrue(any(isinstance(h, urllib.request.ProxyHandler) and h.proxies.get('https')
                            for h in plain.handlers))
        # ... ours has none: ProxyHandler({}) stands in for that default and, with no proxy, registers no handler
        # at all (OpenerDirector.add_handler), so no request of the lock goes through a proxy
        self.assertEqual([h for h in opener.handlers if isinstance(h, urllib.request.ProxyHandler)], [])
        for scheme in ('http', 'https'):
            self.assertFalse(any(isinstance(h, urllib.request.ProxyHandler)
                                 for h in opener.handle_open.get(scheme, [])), scheme)
        source = (base.RFS / 'usr/local/lib/thinclient/tclock.py').read_text(encoding='utf-8')
        part = source[source.index('def flow_opener('):source.index('def end_signin(')]
        self.assertIn('urllib.request.ProxyHandler({})', part)
        self.assertTrue(any(isinstance(h, urllib.request.HTTPCookieProcessor) for h in opener.handlers))
        self.assertTrue(any(isinstance(h, tclock._NoRedirect) for h in opener.handlers))

    def test_the_lock_browser_has_no_proxy_either_and_finds_the_host_the_same_way(self):
        lock = (base.RFS / 'usr/local/sbin/thinclient-lock').read_text(encoding='utf-8')
        start = lock[lock.index('    def start_browser'):lock.index('    def start_picture')]
        self.assertNotIn('proxy', start.lower())
        self.assertNotIn('host-resolver', start)
        settings = (base.RFS / 'usr/local/lib/thinclient/tcsettings.py').read_text(encoding='utf-8')
        for word in ('--proxy-server', '--proxy-pac-url', '--host-resolver-rules', '--host-rules', "'ProxyMode'",
                     "'ProxySettings'", "'ProxyServer'"):
            self.assertNotIn(word, settings, word)
        self.assertIn("'DnsOverHttpsMode': 'off'", settings)   # Chromium asks the system's hosts file, as Python does
        tailnet = (base.RFS / 'usr/local/sbin/thinclient-tailnet').read_text(encoding='utf-8')
        self.assertIn("kept += [HOSTS_BEGIN] + [f'{address} {h}' for h in hosts] + [HOSTS_END]", tailnet)


class PageTest(unittest.TestCase):
    PAGE = (base.RFS / 'usr/share/thinclient/pages/lock.html').read_text(encoding='utf-8')

    def test_the_lock_page_draws_the_field_only_when_given(self):
        script = self.PAGE.split('<script>\n', 1)[1]
        self.assertIn("const line = q.get('i') || '';", script)
        self.assertIn("const ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ';", script)
        self.assertEqual(len(set('23456789ABCDEFGHJKMNPQRSTUVWXYZ')), 31)
        self.assertEqual(tclock.PHONE_ALPHABET, '23456789ABCDEFGHJKMNPQRSTUVWXYZ')
        self.assertIn("location.replace('#' + location.hash.slice(1) + '&k=' + typed);", script)
        self.assertIn('if (left <= 0) { shut(); return; }', script)       # after the seconds: no keys
        self.assertIn('field.disabled = true', script)
        self.assertNotIn('fetch(', script)          # the page calls nobody
        self.assertNotIn('innerHTML', script)
        self.assertNotIn('console.', script)

    def test_typed_in_reads_only_the_lock_pages_own_address(self):
        url = tclock.page_url('locked', 'Asha', base.SIGNIN, {'seconds': 14})
        self.assertEqual(tclock.typed_in(url + '&k=k7'), 'K7')
        self.assertEqual(tclock.typed_in(url), '')
        self.assertEqual(tclock.typed_in(url + '&k=K7&k=M3'), '')
        self.assertEqual(tclock.typed_in(url + '&k=IO'), '')
        self.assertEqual(tclock.typed_in('https://sso.example.org/#k=K7'), '')

    def test_the_views(self):
        q = fragment(tclock.page_url('locked', 'Asha', base.SIGNIN, {'busy': True}))
        self.assertEqual(q['y'], ['1'])
        q = fragment(tclock.page_url('locked', 'Asha', base.SIGNIN, {'seconds': 99}))
        self.assertNotIn('c', q)
        self.assertEqual(fragment(tclock.page_url('locked', 'Asha', '', {'say': 'wrong'}))['w'],
                         ['Wrong code. Start again on your phone.'])
        self.assertEqual(tclock.PHONE_TEXTS, {
            'line': 'Initiate login on your phone', 'qr': 'Show QR',
            'wrong': 'Wrong code. Start again on your phone.', 'failed': 'Not signed in. Start again on your phone.'})


if __name__ == '__main__':
    unittest.main()
