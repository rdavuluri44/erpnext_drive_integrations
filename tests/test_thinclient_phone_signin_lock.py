"""P422 (owner, 1 January 2027): unlocking the thin client's lock with the two characters the company phone app shows.

The lock draws the field on its own page only with lock.phone_unlock on and the root helper's last "offered" answer
saying unlock; otherwise exactly today's page. The lock service runs the sign-in service's computer-signin flow
itself (tclock.computer_signin), only after both characters were typed, and compares the person exactly as after a
passkey (tclock.same_person). A failure never unlocks: the only unlock stays _unlock. N and the note are in no
address and no log. "Show QR" (today's Unlock) stands for everybody. The service and its library are imported for
real; the helper, the sign-in service, sway and Chromium are faked (test_thinclient_lock's fakes). Written with AI
assistance (Claude).
"""
import json
import sys
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_lock as base  # noqa: E402  (its fakes; imported as a module, so its tests run once, there)

tclock, lockd = base.tclock, base.lockd
ORIGIN = 'https://sso.example.org'
EXECUTOR = ORIGIN + '/api/v3/flows/executor/computer-signin/'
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
        self.offered = {'unlock': True, 'listening': True}
        self.field = {}
        self.typed = {'note': NOTE, 'number': N}
        self.states = []
        self.calls = []
        self.flow = ('signed_in', 'authentik_session=s1')
        self.flow_asked = []

    def phone(self, verb, args=None):
        self.calls.append((verb, dict(args or {})))
        if verb == 'phone-offered':
            return dict(self.offered)
        if verb == 'phone-field':
            return dict(self.field)
        if verb == 'phone-typed':
            return dict(self.typed)
        if verb == 'phone-state':
            return dict(self.states.pop(0)) if self.states else {}
        return {}

    def computer_signin(self, origin, characters, ask_note):
        self.flow_asked.append((origin, characters))
        self.note_answer = ask_note(F)
        if isinstance(self.flow, Exception):
            raise self.flow
        return self.flow

    def whoami(self, origin, cookie):
        self.asked = (origin, cookie)
        return self.me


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
        self.s = dict(tclock.DEFAULTS, phone_unlock=True)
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
        self.system.field = {'seconds_left': seconds}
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

    def test_switch_off_is_exactly_todays_page_and_asks_nothing(self):
        self.s['phone_unlock'] = False
        self.lock()
        self.system.field = {'seconds_left': 14}
        for _ in range(3):
            self.tick()
        self.assertEqual(self.system.calls, [])
        self.assertEqual(self.system.started_urls[0], tclock.page_url('locked', 'Asha', base.SIGNIN))
        self.assertEqual(self.pages(), [])

    def test_server_off_or_unknown_is_todays_page(self):
        for offered in ({'unlock': False, 'listening': True}, {'unlock': True, 'listening': False}, {'unlock': True},
                        {'unknown': True}, {}):
            self.fresh()
            self.system.offered = offered
            self.lock()
            self.system.field = {'seconds_left': 14}
            self.tick()
            self.assertEqual(self.system.started_urls[0], tclock.page_url('locked', 'Asha', base.SIGNIN), offered)
            self.assertNotIn('phone-field', [v for v, _ in self.system.calls])

    def test_a_radio_that_comes_back_brings_the_line_back_at_rest(self):
        # 1 January 2027: no working or switched-on Bluetooth: today's lock page; when it comes back, the line too
        self.system.offered = {'unlock': True, 'listening': False}
        self.lock()
        self.assertNotIn('i', fragment(self.system.started_urls[0]))
        self.system.offered = {'unlock': True, 'listening': True}
        for _ in range(lockd.PHONE_OFFERED_SECONDS):
            self.tick()
        self.assertEqual(fragment(self.pages()[-1])['i'], ['Initiate login on your phone'])
        self.system.offered = {'unlock': True, 'listening': False}
        for _ in range(lockd.PHONE_OFFERED_SECONDS):
            self.tick()
        self.assertNotIn('i', fragment(self.pages()[-1]))
        self.assertEqual(fragment(self.pages()[-1])['b'], ['Unlock'])

    def test_the_radio_going_never_takes_the_passkey_page_away(self):
        self.lock()
        self.system.cdp.page(self.locker.main, base.SIGNIN)     # Show QR pressed: the passkey page
        self.tick()
        self.system.offered = {'unlock': True, 'listening': False}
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
        self.assertEqual(self.system.calls[0], ('phone-offered', {}))

    def test_the_field_opens_while_a_start_is_heard_and_goes_again(self):
        self.lock()
        self.open_field(14)
        self.assertIn(('phone-field', {'place': 'locked'}), self.system.calls)
        self.system.field = {}
        self.tick()
        q = fragment(self.pages()[-1])
        self.assertNotIn('c', q)
        self.assertEqual(q['i'], ['Initiate login on your phone'])

    def test_the_right_code_of_the_signed_in_person_unlocks(self):
        self.system.me = ME
        self.lock()
        self.open_field()
        self.type_code('K7')
        self.assertFalse(self.locker.locked)
        self.assertEqual(self.system.flow_asked, [(ORIGIN, 'K7')])
        self.assertEqual(self.system.asked, (ORIGIN, 'authentik_session=s1'))
        self.assertIn(('phone-typed', {'characters': 'K7', 'browser': F, 'place': 'locked'}), self.system.calls)
        self.assertIn(('phone-end', {'end': 'unlocked'}), self.system.calls)
        self.assertEqual(self.system.sway_cmds[-1], 'mode default; workspace desk')
        self.assertIsNone(tclock.locked_pid(self.state))

    def test_the_note_after_wait_comes_from_state(self):
        self.system.me = ME
        self.system.typed = {'wait': True}
        self.system.states = [{'state': 'waiting'}, {'note': NOTE, 'number': N}]
        self.lock()
        self.open_field()
        self.type_code()
        self.assertEqual(self.system.note_answer, {'note': NOTE, 'number': N})
        self.assertFalse(self.locker.locked)

    def test_a_note_that_never_comes_is_a_failure(self):
        self.system.me = ME
        self.system.typed = {'wait': True}
        self.system.states = [{'state': 'waiting'}] * 100
        self.lock()
        self.open_field()
        self.type_code()
        self.assertIsNone(self.system.note_answer)
        self.assertLessEqual(len([v for v, _ in self.system.calls if v == 'phone-state']),
                             lockd.PHONE_NOTE_SECONDS + 1)

    def test_no_typing_while_the_field_is_shut(self):
        self.lock()
        self.type_code('K7')                        # no field open: the characters count for nothing
        self.assertEqual(self.system.flow_asked, [])
        self.assertTrue(self.locker.locked)

    def test_no_field_while_the_qr_passkey_page_is_open(self):
        self.lock()
        self.system.cdp.page(self.locker.main, base.SIGNIN)     # Show QR pressed: the passkey page
        self.tick()
        asked = len(self.system.calls)
        self.system.field = {'seconds_left': 14}
        self.tick()
        self.tick()
        self.assertNotIn('phone-field', [v for v, _ in self.system.calls[asked:]])
        self.assertEqual(self.pages(), [])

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
        self.system.typed = {'code': 'wrong_code'}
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
        # every outcome goes through _phone_finish; only the same person reaches _unlock
        source = (base.RFS / 'usr/local/sbin/thinclient-lock').read_text(encoding='utf-8')
        finish = source[source.index('    def _phone_finish'):source.index('    def _note_account')]
        self.assertEqual(finish.count('self._unlock()'), 1)
        self.assertLess(finish.index('tclock.same_person('), finish.index('self._unlock()'))
        run = source[source.index('    def _phone_run'):source.index('    def _phone_finish')]
        self.assertNotIn('_unlock', run)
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


class FlowTest(unittest.TestCase):
    """tclock.computer_signin against a fake sign-in service."""

    class Opener:
        def __init__(self, answers):
            self.answers, self.requests = list(answers), []

        def open(self, request, timeout=None):
            self.requests.append(request)
            status, body = self.answers.pop(0)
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

    def run_flow(self, answers, note=None, characters='k7'):
        opener = self.Opener(answers)
        jar = [self.Cookie('authentik_session', 'abc'), self.Cookie('authentik_csrf', 'c1')]
        asked = []

        def ask(browser):
            asked.append(browser)
            return {'note': NOTE, 'number': N} if note is None else note
        outcome = tclock.computer_signin(ORIGIN, characters, ask, opener=opener, jar=jar)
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
        self.assertEqual(last.get_header('X-authentik-csrf'), 'c1')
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

    def test_only_https_origins(self):
        for origin in ('http://sso.example.org', 'https://sso.example.org/path', ''):
            self.assertEqual(tclock.computer_signin(origin, 'K7', lambda b: {}, opener=self.Opener([]), jar=[]),
                             ('failed', ''))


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
