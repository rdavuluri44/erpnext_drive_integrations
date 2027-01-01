"""The Web app's + tab and "Ask admin to allow" (owner, 27 December 2026: "can we allow user to add another tab like a
regular browser and type the url. he gets blocked msg and build a 'ask admin to allow' button so that the address and
any other info will be shared to admin"; "yes, build the + tab and ask admin button"). The ask's way out (tcask.py, the
native helper, thinclient-web-ctl), the strip's title for a typed address (tcwindow), the extension (background.js,
blocked.js, tabs.js) and the agreed texts. Chromium, sway and the ERP are not run; the image's own files are imported
for real. Written with AI assistance (Claude)."""
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.parse
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_thinclient_web as web  # noqa: E402  (its fakes and the extension harness)

import tcask  # noqa: E402
import tcwindow  # noqa: E402

RFS = web.RFS
EXT = RFS / 'usr/share/thinclient/web-extension'
GUIDE = web.ROOT / 'docs/guides/thin-clients.md'
WEB_GUIDE = web.ROOT / 'docs/guides/thin-client-web.md'
# The agreed table (owner, 27 December 2026), word for word.
AGREED = {
    'hint': 'Type or paste a website address',
    'ask': 'This site is not on our list. Why do you need it?',
    'askButton': 'Ask admin to allow',
    'cancel': 'Cancel',
    'sent': 'Sent to your administrator.',
    'never': 'This site is not allowed.',
    'failed': 'Could not send. Nothing was sent. Please try again.',   # owner, 27 December 2026
    'tooMany': 'You have asked for many sites today. Try again tomorrow, or talk to your administrator.',
    'notReadable': 'This is not a website address. Check it and try again.',   # owner, 27 December 2026: "go with c"
    'unsure': 'No answer yet. It may have been sent. Ask again only if nobody answers.',   # owner, 27 December, "go"
    'back': 'Back',                                                                        # owner, 27 December, "go"
}


def bt_host():
    return web.load('tc_webbt_plus', RFS / 'usr/local/sbin/thinclient-web-bt-host')


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TheAddress(unittest.TestCase):
    def test_only_http_and_https_without_a_password_and_without_the_fragment(self):
        self.assertEqual(tcask.clean_url('https://x.example/a?b=1#part'), 'https://x.example/a?b=1')
        self.assertEqual(tcask.clean_url('http://x.example/'), 'http://x.example/')
        for bad in ('ftp://x.example/', 'javascript:alert(1)', 'https://user:pw@x.example/', 'https://u@x.example/',
                    'https:///path', 'https://x.example/a b', 'https://x.example:99999/', '', None, 5,
                    'https://x.example/' + 'a' * 2000, 'file:///etc/passwd', 'chrome://settings'):
            self.assertIsNone(tcask.clean_url(bad), bad)
        self.assertEqual(len(tcask.clean_url('https://x.example/' + 'a' * 1982)), 2000)

    def test_the_log_gets_the_host_only(self):
        self.assertEqual(tcask.host_of('https://Mail.Example.com/inbox?token=1#x'), 'mail.example.com')
        self.assertEqual(tcask.host_of(None), '')

    def test_the_reason(self):
        self.assertEqual(tcask.clean_reason('  for the\ttender\n '), 'for the tender')
        self.assertEqual(len(tcask.clean_reason('x' * 500)), 300)
        self.assertEqual(tcask.clean_reason(None), '')


class TheWayToTheErp(unittest.TestCase):
    ASK = {'id': 'a' * 16, 'url': 'https://tender.example.org/notice?id=7', 'from_url': 'https://www.tax.example.org/x',
           'reason': 'for the tender'}

    def post(self, reply=None, error=None, ask=None):
        seen = []

        def opener(request, timeout):
            seen.append((request.full_url, json.loads(request.data), request.get_method(), timeout))
            if error:
                raise error
            return Answer(json.dumps(reply).encode())
        return tcask.post('https://erp.example.com', 'v1.t.s', ask or self.ASK, opener=opener), seen

    def test_the_call_and_its_fields(self):
        got, seen = self.post({'message': {'ok': True, 'state': 'sent'}})
        self.assertEqual(got, {'state': 'sent'})
        url, body, method, _ = seen[0]
        self.assertEqual(url, 'https://erp.example.com/api/method/erpnext_drive_integrations.thinclient_sessions.'
                              'web_sites_api.ask_from_pc')
        self.assertEqual(method, 'POST')
        self.assertEqual(body, {'ticket': 'v1.t.s', 'url': 'https://tender.example.org/notice?id=7', 'client': 'thin',
                                'reason': 'for the tender', 'from_url': 'https://www.tax.example.org/x'})
        _, seen = self.post({'message': {'ok': True, 'state': 'sent'}}, ask=dict(self.ASK, from_url=None))
        self.assertNotIn('from_url', seen[0][1], 'only when a link led there')

    def test_the_answers(self):
        for reply, want in (({'message': {'ok': True, 'state': 'waiting'}}, {'state': 'waiting'}),
                            ({'message': {'ok': True, 'state': 'never'}}, {'state': 'never'}),
                            ({'message': {'ok': True, 'state': 'allowed'}}, {'state': 'allowed'}),
                            ({'message': {'ok': False, 'error': 'too_many'}}, {'error': 'too_many'}),
                            ({'message': {'ok': False, 'error': 'no_reason'}}, {'error': 'no_reason'}),
                            ({'message': {'ok': False, 'error': 'not_address'}}, {'error': 'not_address'}),
                            ({'message': {'ok': True, 'state': 'maybe'}}, {'result': 'unknown'}),
                            ({'message': 'x'}, {'result': 'unknown'})):
            self.assertEqual(self.post(reply)[0], want)

    def test_a_missing_call_or_a_refused_ticket_changes_nothing_and_a_failure_says_so(self):
        def http(code):
            return urllib.error.HTTPError('u', code, 'x', {}, None)
        self.assertEqual(self.post(error=http(404))[0], {'result': 'unknown'})   # the ERP has no such call yet
        self.assertEqual(self.post(error=http(403))[0], {'result': 'unknown'})   # as for `blocked`
        self.assertEqual(self.post(error=http(500))[0], {'result': 'failed'})
        self.assertEqual(self.post(error=urllib.error.URLError(OSError('down')))[0], {'result': 'failed'})
        self.assertEqual(tcask.post('https://erp.example.com', '', self.ASK), {'result': 'failed'})


class TheWayThroughTheSandbox(unittest.TestCase):
    def test_the_helper_hands_the_ask_over_and_reads_the_answer(self):
        host = bt_host()
        with tempfile.TemporaryDirectory() as run:
            ask = {'type': 'ask', 'id': 'b' * 16, 'url': 'https://tender.example.org/n?id=7#top',
                   'from_url': 'https://www.tax.example.org/x', 'reason': 'tender'}
            self.assertEqual(host.ask(ask, run), {'type': 'ask', 'ok': True})
            self.assertEqual(host.ask(dict(ask, url='ftp://x.example/'), run), {'type': 'ask', 'ok': False})
            self.assertEqual(host.ask(dict(ask, id='../x'), run), {'type': 'ask', 'ok': False})
            self.assertEqual(host.ask_answer({'id': 'b' * 16}, run), {'type': 'ask-answer', 'answer': None})
            logged, posted = [], []
            asker = tcask.Asker(logged.append, lambda o, t, a: posted.append((o, t, a)) or {'state': 'sent'})
            self.assertEqual(asker.run_once(run, lambda: 'v1.t.s', 'https://erp.example.com'), 1)
            self.assertEqual(posted, [('https://erp.example.com', 'v1.t.s',
                                       {'id': 'b' * 16, 'url': 'https://tender.example.org/n?id=7',
                                        'from_url': 'https://www.tax.example.org/x', 'reason': 'tender'})])
            self.assertFalse(os.path.exists(os.path.join(run, tcask.ASKS_FILE)), 'taken')
            self.assertEqual(host.ask_answer({'id': 'b' * 16}, run), {'type': 'ask-answer', 'answer': {'state': 'sent'}})
            # the log: the host only, never the address's path, its "?" or "#" part, or the reason
            self.assertEqual(logged, ['ask: a person asked for a website (tender.example.org): sent'])
            self.assertEqual(asker.run_once(run, lambda: 'v1.t.s', 'https://erp.example.com'), 0, 'nothing new')

    def test_without_a_ticket_the_page_hears_it_did_not_work(self):
        host = bt_host()
        with tempfile.TemporaryDirectory() as run:
            host.ask({'type': 'ask', 'id': 'c' * 16, 'url': 'https://x.example/', 'reason': 'r'}, run)
            tcask.Asker(lambda _l: None, lambda *a: self.fail('no call without a ticket')).run_once(
                run, lambda: '', 'https://erp.example.com')
            self.assertEqual(tcask.read_answer(run, 'c' * 16), {'result': 'failed'})

    def test_at_most_five_wait_and_twenty_answers_are_kept(self):
        with tempfile.TemporaryDirectory() as run:
            oks = [tcask.add_ask(run, {'id': f'{i:016x}', 'url': 'https://x.example/', 'reason': 'r'}) for i in range(7)]
            self.assertEqual(oks, [True] * 5 + [False] * 2)
            for i in range(25):
                tcask.write_answer(run, f'{i:016x}', {'state': 'sent'})
            data = json.loads(Path(run, tcask.ANSWERS_FILE).read_text())
            self.assertEqual(len(data), 20)
            self.assertIn(f'{24:016x}', data)
            self.assertEqual([n for n in os.listdir(run) if n.endswith('.new')], [], 'no file left half-written')


class TheRootService(web.CtlCase):
    def test_a_typed_address_opens_as_its_own_window_only_while_the_browser_runs(self):
        self.assertFalse(self.ctl.open_address('https://www.tax.example.org/a'))     # no Web browser yet
        self.kiosk('show')
        self.assertTrue(self.ctl.open_address('https://www.tax.example.org/a?b=1#c'))
        self.assertIn(('open', 'https://www.tax.example.org/a?b=1'), self.system.calls)
        self.assertFalse(self.ctl.open_address('chrome://settings'))
        self.assertFalse(self.ctl.open_address('https://u:p@x.example/'))
        self.assertIs(self.window.on_address.__func__, web.ctl_mod.Ctl.open_address)

    def test_the_asks_are_answered_from_the_session_folder(self):
        self.assertEqual(self.ctl.answer_asks(lambda: 't', 'https://erp.example.com'), 0)   # no session: nothing
        self.kiosk('show')
        run = os.path.join(self.ctl.session, 'run')
        tcask.add_ask(run, {'id': 'd' * 16, 'url': 'https://x.example/', 'reason': 'r'})
        self.ctl.asker = tcask.Asker(lambda _l: None, lambda o, t, a: {'error': 'too_many'})
        self.assertEqual(self.ctl.answer_asks(lambda: 't', 'https://erp.example.com'), 1)
        self.assertEqual(tcask.read_answer(run, 'd' * 16), {'error': 'too_many'})


    def test_the_sign_out_stops_a_round_and_sends_what_waits_within_15_seconds(self):
        """Review of 27 December 2026: a round can no longer hold the sign-out past tcweb.Client's 60 seconds."""
        import time
        self.kiosk('show')
        run = os.path.join(self.ctl.session, 'run')
        started, sent = threading.Event(), []

        def slow(o, t, a, timeout=None):
            started.set()
            time.sleep(30)                     # a name lookup that hangs: no timeout covers it
            return {'state': 'sent'}
        self.ctl.asker = tcask.Asker(lambda _l: None, slow)
        tcask.add_ask(run, {'id': 'e' * 16, 'url': 'https://x.example/', 'reason': 'r'})
        round_ = threading.Thread(target=self.ctl.answer_asks, args=(lambda: 't', 'https://erp.example.com'))
        round_.start()
        self.assertTrue(started.wait(5))
        self.ctl.ask_ticket = lambda: 't'
        tcask.add_ask(run, {'id': 'f' * 16, 'url': 'https://y.example/', 'reason': 'r'})
        begun = time.monotonic()
        self.ctl.asker.poster = lambda o, t, a, timeout=None: sent.append(a['id']) or {'state': 'sent'}
        self.ctl.end()
        self.assertLess(time.monotonic() - begun, 5, 'the round under way stopped at once')
        round_.join(5)
        self.assertFalse(round_.is_alive())
        self.assertEqual(sent, ['f' * 16], "the sign-out's own round sent what waited")
        self.assertFalse(self.ctl.asker.stop.is_set())
        self.assertEqual(web.ctl_mod.ASK_END_TOTAL, 15)

    def test_the_idle_wipe_holds_the_ask_lock(self):
        self.kiosk('show')
        self.assertTrue(self.ctl.ask_lock.acquire())     # a round under way
        try:
            self.assertFalse(self.ctl._wipe_after_asks(show_desk=False), 'waits for the next tick')
            self.assertTrue(self.ctl.asker.stop.is_set(), 'the round is told to stop')
            self.assertEqual(self.ctl.answer_asks(lambda: 't', 'https://erp.example.com'), 0, 'no new round')
            self.assertTrue(self.ctl.has_session())
        finally:
            self.ctl.ask_lock.release()
        self.assertTrue(self.ctl._wipe_after_asks(show_desk=False))
        self.assertFalse(self.ctl.has_session())
        self.assertFalse(self.ctl.asker.stop.is_set())


class ARound(unittest.TestCase):
    """Review of 27 December 2026: a round of asks has a deadline in all and stops when told; the asks file is taken by
    moving it first, so one written meanwhile is never deleted."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.run = self.dir.name
        for n in 'ab':
            tcask.add_ask(self.run, {'id': n * 16, 'url': f'https://{n}.example/', 'reason': 'r'})

    def tearDown(self):
        self.dir.cleanup()

    def test_a_round_ends_by_its_deadline(self):
        import time
        asker = tcask.Asker(lambda _l: None, lambda o, t, a: time.sleep(5) or {'state': 'sent'})
        begun = time.monotonic()
        self.assertEqual(asker.run_once(self.run, lambda: 't', 'https://erp.example.com', total=0.3), 2)
        self.assertLess(time.monotonic() - begun, 2)
        self.assertEqual(tcask.read_answer(self.run, 'a' * 16), {'result': 'unsure'}, 'it went out, no answer')
        self.assertEqual(tcask.read_answer(self.run, 'b' * 16), {'result': 'failed'}, 'never sent')

    def test_a_stopped_round_sends_nothing(self):
        asker = tcask.Asker(lambda _l: None, lambda *a: self.fail('nothing is sent'))
        asker.stop.set()
        self.assertEqual(asker.run_once(self.run, lambda: 't', 'https://erp.example.com'), 2)
        self.assertEqual(tcask.read_answer(self.run, 'a' * 16), {'result': 'failed'})

    def test_an_asks_file_written_meanwhile_stays(self):
        real = tcask._read

        def meanwhile(path, remove):
            got = real(path, remove)
            if path.endswith('.taken'):
                tcask.add_ask(self.run, {'id': 'c' * 16, 'url': 'https://c.example/', 'reason': 'r'})
            return got
        with mock.patch.object(tcask, '_read', meanwhile):
            self.assertEqual(len(tcask.take_asks(self.run)), 2)
        self.assertEqual([a['id'] for a in tcask.take_asks(self.run)], ['c' * 16])
        self.assertEqual([n for n in os.listdir(self.run) if n.endswith('.taken')], [])


class TheErpsRefusals(unittest.TestCase):
    """The ERP side, 27 December 2026 (CONTRACT section 16): `failed` (500, the server could not take the request) and
    403 `tc_session_ended` count as no connection (the page's TEXTS.failed); other 403s and 404 change nothing;
    `not_address` stays "This site is not allowed."."""
    ASK = TheWayToTheErp.ASK
    post = TheWayToTheErp.post

    @staticmethod
    def refused(code, error):
        body = json.dumps({'message': {'ok': False, 'error': error, 'message': 'x'}}).encode()
        return urllib.error.HTTPError('u', code, 'x', {}, io.BytesIO(body))

    def test_failed_and_an_ended_session_are_no_connection(self):
        for error in (self.refused(500, 'failed'), self.refused(403, 'tc_session_ended'),
                      self.refused(503, 'ws_unavailable'), urllib.error.HTTPError('u', 429, 'x', {}, None)):
            self.assertEqual(self.post(error=error)[0], {'result': 'failed'}, error)
        for error in ('failed', 'tc_session_ended'):
            self.assertEqual(self.post({'message': {'ok': False, 'error': error}})[0], {'result': 'failed'})

    def test_other_refusals_change_nothing(self):
        for error in (self.refused(403, 'tc_bad_ticket'), self.refused(403, 'tc_old_ticket'),
                      self.refused(403, 'ws_not_work'), self.refused(404, 'x')):
            self.assertEqual(self.post(error=error)[0], {'result': 'unknown'}, error)
        self.assertEqual(self.post(error=self.refused(403, 'not_address'))[0], {'error': 'not_address'})

    def test_the_page_shows_them_as_no_connection(self):
        page = (EXT / 'blocked.js').read_text(encoding='utf-8')
        self.assertIn("if (a.result === 'failed') return TEXTS.failed;", page)
        self.assertIn("if (a.error === 'not_address') return TEXTS.never;", page)
        self.assertIn("failed: 'Could not send. Nothing was sent. Please try again.',", page)   # owner, 27 December 2026


class TheSignOut(web.CtlCase):
    """Asks are sent before the session ends, never after (the ERP side, 27 December 2026)."""

    def test_an_ask_still_waiting_is_sent_before_the_wipe_and_none_after(self):
        self.kiosk('show')
        run = os.path.join(self.ctl.session, 'run')
        tcask.add_ask(run, {'id': 'e' * 16, 'url': 'https://x.example/', 'reason': 'r'})
        posted = []

        def poster(origin, ticket, ask, timeout=10):
            posted.append((ticket, ask['id'], timeout, ('stop',) in self.system.calls))
            return {'state': 'sent'}
        self.ctl.asker = tcask.Asker(lambda _l: None, poster)
        self.ctl.ask_ticket = lambda: 'v1.t.s'
        self.ctl.desk_origin = lambda: 'https://erp.example.com'
        self.kiosk('end')
        self.assertEqual(posted, [('v1.t.s', 'e' * 16, web.ctl_mod.ASK_END_SECONDS, False)])   # before the stop
        self.assertFalse(self.ctl.has_session())
        self.assertEqual(self.ctl.answer_asks(lambda: 'v1.t.s', 'https://erp.example.com'), 0)  # nothing after

    def test_a_round_in_flight_finishes_before_the_sign_out_goes_ahead(self):
        self.ctl.ask_lock.acquire()          # a round of asks being sent
        done = []
        t = threading.Thread(target=lambda: done.append(self.kiosk('end')))
        t.start()
        t.join(0.3)
        self.assertEqual(done, [], 'the sign-out waits for the round')
        self.ctl.ask_lock.release()
        t.join(5)
        self.assertEqual(len(done), 1)

    def test_without_the_service_the_sign_out_still_wipes(self):
        self.kiosk('show')
        self.ctl.ask_ticket = None
        self.kiosk('end')
        self.assertFalse(self.ctl.has_session())


def b64(text):
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip('=')


class TheStripsTitle(unittest.TestCase):
    def sway(self):
        s = tcwindow.Sway(connect=lambda: None)
        s.command = lambda text: None
        s.clock = lambda: 100.0
        return s

    def test_a_typed_address_is_handed_on_once_and_its_window_is_that_tab(self):
        s = self.sway()
        s.strip = 1
        url = 'https://www.tax.example.org/a?b=1'
        self.assertIsNone(s._strip_title(f'tcweb-tabs +2 80 - - - 3:+2:{b64(url)}'))
        self.assertEqual(s.active, '+2')
        self.assertEqual(s.take_address(), ('+2', url))
        self.assertIsNone(s.take_address(), 'once')
        s._strip_title(f'tcweb-tabs +2 80 - - - 3:+2:{b64(url)}')
        self.assertIsNone(s.take_address(), 'the same request again: nothing')
        # an open site's window has the same app; the typed address's window still belongs to the + tab
        s.groups[5], s.app_ids[5] = 'tax', 'chrome-www.tax.example.org__a-Default'
        s._assign(6, 'chrome-www.tax.example.org__a-Default')
        self.assertEqual(s.groups[6], '+2')
        s._assign(7, 'chrome-www.tax.example.org__a-Default')
        self.assertEqual(s.groups[7], 'tax', 'once: a later window of that app is the site\'s second window')

    def test_only_http_and_https_addresses_are_handed_on(self):
        s = self.sway()
        for bad in ('chrome://settings', 'file:///etc/passwd', 'https://x.example/a b', 'javascript:1'):
            s._strip_title(f'tcweb-tabs +1 80 - - - 9{len(bad)}:+1:{b64(bad)}')
            self.assertIsNone(s.take_address(), bad)
        self.assertIsNone(tcwindow.typed_address(b64('https://x.example/' + 'a' * 2000)))
        self.assertIsNone(tcwindow.STRIP_TITLE.match('tcweb-tabs +x 80 - - - -'))
        self.assertIsNone(tcwindow.STRIP_TITLE.match('tcweb-tabs - 80 - - - 1:tax:aGk'), 'a site is not a + tab')

    def test_the_wipe_forgets_the_typed_addresses(self):
        s = self.sway()
        s._strip_title(f'tcweb-tabs +1 80 - - - 1:+1:{b64("https://x.example/")}')
        s.reset_tabs()
        self.assertEqual((s.pending_address, s.take_address()), ({}, None))


PLUS_SCENARIO = r"""
(async () => {
  const out = {};
  const STRIPTAB = {id: 1, windowId: 1, url: STRIP};
  const w = world({}, [STRIPTAB, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'}], {1: 'app', 2: 'app'});
  const asks = [];
  w.chrome.runtime.sendNativeMessage = (host, msg, cb) => {
    asks.push(msg);
    if (msg.type === 'ask') cb({type: 'ask', ok: true});
    else if (msg.type === 'ask-answer') cb({type: 'ask-answer', answer: asks.filter((m) => m.type === 'ask-answer').length > 1
                                                ? {state: 'sent'} : null});
    else cb({ok: true});
  };
  await settle();
  w.open({id: 2, windowId: 2, url: 'https://www.tax.example.org/x'}, 'app');
  await settle();
  await w.say({cmd: 'new'});
  out.box = w.store.st.tabs.filter((t) => t.plus);
  out.active = w.store.st.active;
  out.refused = await w.say({cmd: 'go', site: '+1', text: 'tender.example.org/notice?id=7#top'});
  out.blocked = w.store.st.tabs.find((t) => t.site === '+1');
  out.bad = await w.say({cmd: 'go', site: '+1', text: 'not an address'});
  await w.say({cmd: 'box', site: '+1'});
  out.back = w.store.st.tabs.find((t) => t.site === '+1').view;
  await w.say({cmd: 'go', site: '+1', text: 'www.tax.example.org/a?b=1'});
  out.addr = w.store.st.addr;
  out.waiting = w.store.st.tabs.find((t) => t.site === '+1');
  w.open({id: 5, windowId: 5, url: 'https://www.tax.example.org/a?b=1'}, 'app');   // thinclient-web-ctl opened it
  await settle();
  out.bound = summary(w.store.st);
  // a link in that window to a refused address: our page in that tab, with the page it came from
  w.chrome.webNavigation.onCommitted.fire({frameId: 0, tabId: 5, url: 'https://www.tax.example.org/a?b=1'});
  await settle();
  w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 5, url: 'https://elsewhere.example/p?q=1',
                                               error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
  await settle();
  out.page = w.T.get(5).url;
  out.desk = w.store.st.desk || null;
  // the Desk's own address typed: it opens in the Desk
  await w.say({cmd: 'new'});
  out.toDeskReply = await w.say({cmd: 'go', site: '+2', text: 'https://erp.example.com/desk/todo'});
  out.toDesk = w.store.st.desk;
  // Ctrl+Tab steps through the + tabs too
  w.chrome.runtime.onMessage.fire({cmd: 'step', by: 1}, {id: 'x'}, () => {});
  await settle();
  out.stepped = w.store.st.active;
  // the ERP answered "allowed" (allowed meanwhile): the + tab opens its address, as the Desk does
  await w.say({cmd: 'new'});
  await w.say({cmd: 'go', site: '+3', text: 'tender.example.org/n'});
  await w.say({cmd: 'open-allowed', site: '+3'});
  out.allowed = {addr: w.store.st.addr, view: w.store.st.tabs.find((t) => t.site === '+3').view};
  await w.say({cmd: 'open-allowed', site: '+1'});                 // a tab with its own window: nothing
  out.allowedAgain = w.store.st.addr;
  // Ask admin to allow: to the native helper, then its answer
  out.answer = await new Promise((r) => w.chrome.runtime.onMessage.fire(
    {cmd: 'ask', url: 'https://elsewhere.example/p?q=1', from: 'https://www.tax.example.org/a?b=1', reason: 'tender'},
    {id: 'x', url: 'chrome-extension://x/blocked.html'}, r));
  out.asks = asks;
  await w.say({cmd: 'close', site: '+2'});
  out.closed = summary(w.store.st).tabs;
  console.log(JSON.stringify(out));
})();
"""


# What is typed in the + tab's box, read the same way by the thin client and the Windows client (the shared table of
# 27 December 2026): an address opened or asked for, 'search:<words>', or 'no' ("This is not a website address.").
TYPED_PRIVATE = ["localhost", "local", "localdomain", "internal", "intranet", "private", "lan", "home", "corp", "home.arpa", "ts.net"]
TYPED_MACHINES = ["server", "nas", "share", "fileserver", "printer", "router", "storage", "backup", "host", "pc"]
TYPED_OURS = ["erp.example.com", "desk.example.com"]
TYPED = [
    ("example.org", "https://example.org/"),
    ("  www.example.org  ", "https://www.example.org/"),
    ("Example.ORG/Path?q=1#part", "https://example.org/Path?q=1"),
    ("http://example.org/a", "http://example.org/a"),
    ("https://example.org", "https://example.org/"),
    ("example.org:8443/x", "https://example.org:8443/x"),
    ("example.org/@name", "https://example.org/@name"),
    ("example.org/a?mail=a@example.net", "https://example.org/a?mail=a@example.net"),
    ("gst portal", "search:gst portal"),
    ("  gst \t  portal ", "search:gst portal"),
    ("gst", "search:gst"),
    ("what?", "search:what?"),
    ("C# course", "search:C# course"),
    ("8471", "search:8471"),
    ("rate 18.5 percent", "search:rate 18.5 percent"),
    ("TDS / TCS rates & dates", "search:TDS / TCS rates & dates"),
    ("login example.org", "search:login example.org"),
    ("Meeting: agenda", "search:Meeting: agenda"),
    ("at 10:30:45", "search:at 10:30:45"),
    ("\u091c\u0940\u090f\u0938\u091f\u0940 \u092a\u094b\u0930\u094d\u091f\u0932", "search:\u091c\u0940\u090f\u0938\u091f\u0940 \u092a\u094b\u0930\u094d\u091f\u0932"),
    ("", "no"),
    ("   ", "no"),
    ("javascript:alert(1)", "no"),
    ("javascript: alert(1)", "no"),
    ("see JavaScript:alert(1)", "no"),
    ("file:///c:/x", "no"),
    ("data:text/html,x", "no"),
    ("mailto:a@example.org", "no"),
    ("ftp://example.org/", "no"),
    ("chrome://settings", "no"),
    ("https://", "no"),
    ("https://me:secret@example.org/", "no"),
    ("me@example.org", "no"),
    ("mail me@example.org today", "no"),
    ("me@server", "no"),
    ("me\uff20example.org", "no"),
    ("look at https://example.org/x?token=1", "no"),
    ("192.168.1.1", "no"),
    ("http://192.168.1.1/admin", "no"),
    ("8.8.8.8", "no"),
    ("127.1", "no"),
    ("printer 192.168.1.20", "no"),
    ("printer 192.168.1.20:9100", "no"),
    ("::1", "no"),
    ("[::1]", "no"),
    ("https://[::1]/", "no"),
    ("ping fe80::1", "no"),
    ("localhost", "no"),
    ("localhost:8080", "no"),
    ("open localhost", "no"),
    ("erp.example.com", "desk:https://erp.example.com/"),
    ("https://erp.example.com/app/x?a=1", "desk:https://erp.example.com/app/x?a=1"),
    # the table: desk: for the Windows client; the thin client knows its one Desk origin only (erp.example.com here)
    ("https://desk.example.com/desk/task/T-1", "no"),
    ("http://erp.example.com/app/x", "no"),
    ("https://erp.example.com:8443/", "no"),
    ("https://me:secret@erp.example.com/", "no"),
    ("see https://erp.example.com/app/x", "no"),
    ("erp", "no"),
    ("Desk", "no"),
    ("a.desk.example.com", "no"),
    ("ERP.example.com. password", "no"),
    ("(erp.example.com)", "no"),
    ("erp\u3002example\u3002com", "desk:https://erp.example.com/"),
    ("TDS/TCS", "search:TDS/TCS"),
    ("GST/IGST", "search:GST/IGST"),
    ("24/7", "search:24/7"),
    ("27/12/2026", "search:27/12/2026"),
    ("and/or", "search:and/or"),
    ("server/share", "no"),
    ("nas/files", "no"),
    ("share/x", "no"),
    ("Fileserver/x", "no"),
    ("printer/queue", "no"),
    ("router/setup", "no"),
    ("storage/x", "no"),
    ("backup/2026", "no"),
    ("host/x", "no"),
    ("pc/files", "no"),
    ("open server/share now", "no"),
    ("site:erp.example.com invoice", "no"),
    ("x=erp.example.com y", "no"),
    ("erp.example.com's login", "no"),
    ("my_erp.example.com-login page", "no"),
    ("see a.erp.example.com:8443/x", "no"),
    ("erp.exam\u200bple.com login", "no"),
    ("e\u00adrp.example.com login", "no"),
    ("erp.exam\u200bple.com", "desk:https://erp.example.com/"),
    ("site:erp/app x", "no"),
    ("ip=192.168.1.20 down", "no"),
    ("ip=192.168.1.\u200b20 down", "no"),
    ("x192.168.1.20y today", "no"),
    ("ip=fe80::1 down", "no"),
    ("addr:fe80::1 down", "no"),
    ("x=nas.lan y", "no"),
    ("url=localhost:8080 y", "no"),
    ("files:server/share x", "no"),
    ("files:ser\u2060ver/share x", "no"),
    ("home loan rates", "search:home loan rates"),
    ("private limited company", "search:private limited company"),
    ("internal audit", "search:internal audit"),
    ("local news", "search:local news"),
    ("work from home rules", "search:work from home rules"),
    ("Home", "search:Home"),
    ("intranet meaning", "search:intranet meaning"),
    ("LAN cable price", "search:LAN cable price"),
    ("Zenith corp.", "search:Zenith corp."),
    ("\"private\" limited", "search:\"private\" limited"),
    ("\"gst portal\"", "search:\"gst portal\""),
    ("what's new in GST", "search:what's new in GST"),
    ("home/x", "no"),
    ("open intranet/news now", "no"),
    ("x=lan/files y", "no"),
    ("pc.corp login", "no"),
    ("\"localhost\" down", "no"),
    ("\"server\"/share x", "no"),
    ("\"server\"/share", "no"),
    ("\u201cserver\u201d/share x", "no"),
    ("'nas'/files x", "no"),
    ("\"erp\"/app x", "no"),
    ("erp.\"example\".com login", "no"),
    ("192.\"168\".1.20 down", "no"),
    ("open C:/Users/x now", "no"),
    ("open /etc/hosts now", "no"),
    ("open //server2/share now", "no"),
    ("server1/share x", "no"),
    ("nas-2/files x", "no"),
    ("home / office", "search:home / office"),
    ("km/h", "search:km/h"),
    ("my example.com", "search:my example.com"),
    ("xerp.example.com page", "search:xerp.example.com page"),
    ("std::vector example", "search:std::vector example"),
    ("version 1.2.3", "search:version 1.2.3"),
    ("999.999.999.999 x", "search:999.999.999.999 x"),
    ("land.language course", "search:land.language course"),
    ("observer/reader", "search:observer/reader"),
    ("\u0915\u094d\u200d\u0937 \u0905\u0930\u094d\u0925", "search:\u0915\u094d\u200d\u0937 \u0905\u0930\u094d\u0925"),
    ("printer", "search:printer"),
    ("Router", "search:Router"),
    ("server", "search:server"),
    ("backup", "search:backup"),
    ("printer price", "search:printer price"),
    ("printers/scanners", "search:printers/scanners"),
    ("erp/app", "no"),
    ("ERP/app/user", "no"),
    ("open desk/files now", "no"),
    ("desk lamp", "search:desk lamp"),
    ("localhost/x", "no"),
    ("nas.lan/files", "no"),
    ("//server/share", "no"),
    ("/ share", "no"),
    ("\\\\server\\share", "no"),
    ("C:\\Users\\x", "no"),
    ("open C:\\Users\\x now", "no"),
    ("/etc/hosts", "no"),
    ("printer.local", "no"),
    ("nas.lan files", "no"),
    ("box.internal", "no"),
    ("pc.name.ts.net", "no"),
    ("Rs.500", "no")
]

# Beyond the table, as the Windows client's code reads them (web.js typed(): SHORT, WORDS_MOST, another scheme).
TYPED_MORE = [
    ("server down", "search:server down"),
    ("Meeting:agenda", "no"),
    ("@ home", "search:@ home"),
    ("x" * 200, "search:" + "x" * 200),
    ("x" * 100 + " " + "y" * 100, "no"),
    # a review of 27 December 2026 (with the Windows client): our names and private addresses anywhere, with anything
    # attached, are never searched; invisible characters are taken out first; a Desk address with `cmd` opens nowhere
    ("site:erp.example.com invoice", "no"),
    ("x=erp.example.com y", "no"),
    ("erp.example.com's login", "no"),
    ("e\u200brp.example.com invoice", "no"),
    ("ip=192.168.1.20 down", "no"),
    ("files:server/share x", "no"),
    ("see [fe80::1]:80 now", "no"),
    ("call localhost:3000 x", "no"),
    ("nas.lan's files", "no"),
    ("gst\u200b portal", "search:gst portal"),
    ("\u2060erp.example.com/app/inv", "desk:https://erp.example.com/app/inv"),
    ("https://erp.example.com/app?cmd=frappe.client.get", "no"),
    ("erp.example.com/x?CMD=y", "no"),
    ("https://erp.example.com/app#x?cmd=y", "no"),
    # a "/" alone, and words with a slash, stay searched (coordinator with the Windows client's reviewer, 27 December)
    ("home / office", "search:home / office"),
    ("and/or", "search:and/or"),
    ("km/h", "search:km/h"),
    ("open C:/Users/x now", "no"),
    ("open /etc/hosts now", "no"),
    ("open //server2/share now", "no"),
    ("server1/share x", "no"),
    ("nas-2/files x", "no"),
]

TYPED_SCENARIO = r"""
(async () => {
  SITES_NOW.text = JSON.stringify(Object.assign({}, SITES, {hosts: SITES.hosts.concat(['html.duckduckgo.com']),
    own: OURS}));
  const w = world({}, [{id: 1, windowId: 1, url: STRIP}], {1: 'app'});
  await settle();
  const out = [];
  const realNow = Date.now;
  let later = 0;
  for (const [text] of CASES) {
    later += 10000;                     // a new case is not the same Desk request as the last one (5 seconds)
    Date.now = () => realNow() + later;
    await w.say({cmd: 'new'});
    const site = w.store.st.active;
    const desk = w.store.st.desk ? w.store.st.desk.seq : 0;
    const reply = await w.say({cmd: 'go', site, text});
    const entry = w.store.st.tabs.find((t) => t.site === site);
    const search = 'https://html.duckduckgo.com/html/?q=';
    const toDesk = w.store.st.desk && w.store.st.desk.seq !== desk ? 'desk:' + SITES.desk + w.store.st.desk.path : '';
    out.push(reply.ok === false ? 'no' : toDesk || (entry.url.startsWith(search)
      ? 'search:' + decodeURIComponent(entry.url.slice(search.length)) : entry.url));
    await w.say({cmd: 'close', site});
  }
  console.log(JSON.stringify(out));
})();
"""


SEARCH_SCENARIO = r"""
(async () => {
  const out = {};
  const STRIPTAB = {id: 1, windowId: 1, url: STRIP};
  const listed = (hosts) => JSON.stringify(Object.assign({}, SITES, {hosts: SITES.hosts.concat(hosts),
    own: ['erp.example.com', 'login.example.com', 'vpn.example.net']}));
  SITES_NOW.text = listed(['html.duckduckgo.com']);
  const w = world({}, [STRIPTAB], {1: 'app'});
  await settle();
  const go = async (text) => {
    await w.say({cmd: 'new'});
    const site = w.store.st.active;
    const reply = await w.say({cmd: 'go', site, text});
    const entry = w.store.st.tabs.find((t) => t.site === site);
    return {reply, url: entry.url, view: entry.view, text: entry.text, addr: w.store.st.addr && w.store.st.addr.url};
  };
  out.words = await go('gst portal');
  out.oneWord = await go('weather');
  out.refused = {};
  for (const text of ['javascript:alert(1)', 'file:///etc/passwd', 'data:text/html,x', 'mailto:a@example.org',
                      'name@example.org', 'write to name@example.org', '192.168.1.10', 'open 10.0.0.1:8080/x',
                      'fe80::1', '[::1]', 'localhost', 'localhost:8080', 'printer.local', 'fx.ts.net help',
                      'erp.example.com', 'erp.example.com login', 'mail.login.example.com', 'vpn.example.net down',
                      'x'.repeat(501) + ' y']) {
    const r = await go(text);
    // not searched: the box stays (ok false), our page for an address, or the Desk's own address goes to the Desk
    out.refused[text.slice(0, 40)] = (r.url || '').includes('duckduckgo') ? r.url : 'not searched';
  }
  // a result through DuckDuckGo's own redirect: the result's address in that tab, through the list
  await w.say({cmd: 'new'});
  const site = w.store.st.active;
  await w.say({cmd: 'go', site, text: 'tax forms'});
  w.open({id: 7, windowId: 7, url: w.store.st.addr.url}, 'app');
  await settle();
  w.chrome.webNavigation.onCommitted.fire({frameId: 0, tabId: 7, url: w.store.st.addr.url});
  await settle();
  const redirect = (to) => 'https://duckduckgo.com/l/?uddg=' + encodeURIComponent(to) + '&rut=abc';
  w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 7, url: redirect('https://www.tax.example.org/forms'),
                                               error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
  await settle();
  out.listedResult = w.T.get(7).url;
  w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 7, url: redirect('https://tender.example.org/a?b=1'),
                                               error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
  await settle();
  out.unlistedResult = w.T.get(7).url;
  w.history.add(7);
  w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 7,
    url: 'https://duckduckgo.com/l/?uddg=' + encodeURIComponent('javascript:alert(1)'),
    error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
  await settle();
  out.badResult = {url: w.T.get(7).url, back: w.wentBack.includes(7)};
  // the administrator removed DuckDuckGo from the list: words are not an address, the box stays
  SITES_NOW.text = listed([]);
  w.tick();
  await settle();
  out.removed = await go('gst portal');
  console.log(JSON.stringify(out));
})();
"""


REVIEW_SCENARIO = r"""
(async () => {
  const out = {};
  SITES_NOW.text = JSON.stringify(Object.assign({}, SITES, {hosts: SITES.hosts.concat(['html.duckduckgo.com']),
    own: ['erp.example.com']}));
  const w = world({}, [{id: 1, windowId: 1, url: STRIP}], {1: 'app'});
  await settle();
  const fire = (msg, sender) => new Promise((r) => w.chrome.runtime.onMessage.fire(msg, Object.assign({id: 'x'}, sender), r));
  // 6: a script in a site's page may not open a + tab or ask
  out.fromSite = await fire({cmd: 'new'}, {url: 'https://www.tax.example.org/x', tab: {id: 2}});
  out.fromSiteAsk = await fire({cmd: 'ask', url: 'https://a.example/', reason: 'r'}, {url: 'https://www.tax.example.org/x'});
  out.plusAfter = w.store.st.tabs.filter((t) => t.plus).length;
  // 1: allowed meanwhile, but the list has not come yet: the window is refused, our page comes back in the + tab
  await w.say({cmd: 'new'});
  const site = w.store.st.active;
  await w.say({cmd: 'go', site, text: 'tender.example.org/n'});
  await w.say({cmd: 'open-allowed', site});
  out.waiting = w.store.st.tabs.find((t) => t.site === site).view;
  w.open({id: 9, windowId: 9, url: 'https://tender.example.org/n'}, 'app');
  await settle();
  out.afterRefused = w.store.st.tabs.find((t) => t.site === site).view;
  // 4: a search result that is our Desk opens in the Desk
  await w.say({cmd: 'new'});
  const s2 = w.store.st.active;
  await w.say({cmd: 'go', site: s2, text: 'tax forms'});
  const results = w.store.st.addr.url;
  w.open({id: 7, windowId: 7, url: results}, 'app');
  await settle();
  w.chrome.webNavigation.onCommitted.fire({frameId: 0, tabId: 7, url: results});
  await settle();
  w.history.add(7);
  w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 7,
    url: 'https://duckduckgo.com/l/?uddg=' + encodeURIComponent('https://erp.example.com/app/todo'),
    error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
  await settle();
  out.desk = w.store.st.desk && w.store.st.desk.path;
  out.wentBack = w.wentBack.includes(7);
  // a refused result, then "Back" on our page: the results again
  w.chrome.webNavigation.onCommitted.fire({frameId: 0, tabId: 7, url: 'https://tender.example.org/x'});   // its error page
  w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 7,
    url: 'https://duckduckgo.com/l/?uddg=' + encodeURIComponent('https://tender.example.org/x'),
    error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
  await settle();
  out.blocked = w.T.get(7).url.startsWith('chrome-extension://x/blocked.html');
  await fire({cmd: 'blocked-back'}, {url: 'chrome-extension://x/blocked.html#u=x', tab: {id: 7}});
  await settle();
  out.back = w.T.get(7).url;
  out.results = results;
  console.log(JSON.stringify(out));
})();
"""


GONE_SCENARIO = r"""
(async () => {
  const out = {};
  const listed = (hosts, sites) => JSON.stringify(Object.assign({}, SITES, {hosts, sites, own: ['erp.example.com']}));
  SITES_NOW.text = listed(SITES.hosts.concat(['html.duckduckgo.com']), SITES.sites);
  const w = world({}, [{id: 1, windowId: 1, url: STRIP}, {id: 2, windowId: 2, url: 'https://www.tax.example.org/x'}],
                  {1: 'app', 2: 'app'});
  await settle();
  w.open({id: 2, windowId: 2, url: 'https://www.tax.example.org/x'}, 'app');
  await settle();
  // a + tab: a search, then a click to a listed site
  await w.say({cmd: 'new'});
  const plus = w.store.st.active;
  await w.say({cmd: 'go', site: plus, text: 'sales'});
  w.open({id: 7, windowId: 7, url: w.store.st.addr.url}, 'app');
  await settle();
  w.T.get(7).url = 'https://sales.example.net/orders';
  // B2: a Desk address with cmd, from a link of a site: closed, never to the Desk, no page of ours
  w.open({id: 8, windowId: 8, url: 'https://erp.example.com/api?cmd=frappe.client.delete', openerTabId: 2}, 'popup');
  await settle();
  out.cmdLink = {open: w.T.has(8), desk: w.store.st.desk || null};
  w.history.add(2);
  w.chrome.webNavigation.onCommitted.fire({frameId: 0, tabId: 2, url: 'https://www.tax.example.org/x'});
  w.chrome.webNavigation.onErrorOccurred.fire({frameId: 0, tabId: 2, url: 'https://erp.example.com/app?cmd=x',
                                               error: 'net::ERR_BLOCKED_BY_ADMINISTRATOR'});
  await settle();
  out.cmdNav = {back: w.wentBack.includes(2), page: w.T.get(2).url, desk: w.store.st.desk || null};
  // B1: the administrator takes tax.example.org and sales.example.net off the list
  SITES_NOW.text = listed(['pay.example.net', 'html.duckduckgo.com'], []);
  w.tick();
  await settle();
  await settle();
  out.after = w.store.st.tabs.map((t) => t.site);
  out.closedWins = w.closedWins;
  console.log(JSON.stringify(out));
})();
"""


def harness(scenario=None):
    text = web.EXTENSION_HARNESS
    head = text[:text.index('(async () => {')]
    # our own pages send the + tab's and the ask's messages (the worker refuses them from a site's page)
    head = head.replace("{id: 'x'}", "{id: 'x', url: 'chrome-extension://x/tabs.html'}")
    head = head.replace('Map, Set, Promise, JSON, Math, Array};',
                        "Map, Set, Promise, JSON, Math, Array, Uint8Array, crypto: require('crypto').webcrypto};")
    return head + (scenario or PLUS_SCENARIO)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class TheExtension(unittest.TestCase):
    def test_the_plus_tab_the_blocked_page_and_the_ask(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'plus.js'
            path.write_text(harness(), encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXT / 'background.js'), 'plus'], capture_output=True,
                                  text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(out['box'], [{'site': '+1', 'win': None, 'tab': None, 'plus': True, 'view': 'box', 'text': '',
                                       'url': '', 'host': ''}])
        self.assertEqual(out['active'], '+1')
        # not on the list: our page in the tab (https assumed), nothing opened
        self.assertEqual(out['refused'], {'ok': True})
        self.assertEqual((out['blocked']['view'], out['blocked']['url'], out['blocked']['host']),
                         ('blocked', 'https://tender.example.org/notice?id=7', 'tender.example.org'))   # no # part
        self.assertEqual(out['bad'], {'ok': False}, 'not an address: the box stays as it is')
        self.assertEqual(out['back'], 'box')
        # allowed: thinclient-web-ctl is asked (the strip's title), and the window that comes is that tab
        self.assertEqual(out['addr'], {'seq': 1, 'tab': '+1', 'url': 'https://www.tax.example.org/a?b=1'})
        self.assertEqual(out['waiting']['view'], '')
        self.assertEqual(out['bound']['tabs'], [['tax', 2], ['+1', 5]])
        self.assertEqual(out['bound']['active'], '+1')
        self.assertEqual(out['page'], 'chrome-extension://x/blocked.html#u=https%3A%2F%2Felsewhere.example%2Fp%3Fq%3D1'
                                      '&f=https%3A%2F%2Fwww.tax.example.org%2Fa%3Fb%3D1')
        self.assertIsNone(out['desk'], 'the Desk is not told: the person asks on our page')
        # a full address of the Desk opens in the Desk, as a link does
        self.assertEqual((out['toDeskReply'], out['toDesk']['path']), ({'ok': True}, '/desk/todo'))
        self.assertEqual(out['stepped'], '', 'from the last tab round to the tiles')
        self.assertEqual(out['answer'], {'state': 'sent'})
        ask = out['asks'][0]
        self.assertEqual({k: ask[k] for k in ('type', 'url', 'from_url', 'reason')},
                         {'type': 'ask', 'url': 'https://elsewhere.example/p?q=1',
                          'from_url': 'https://www.tax.example.org/a?b=1', 'reason': 'tender'})
        self.assertRegex(ask['id'], tcask.ID.pattern)
        self.assertEqual([m['type'] for m in out['asks']], ['ask', 'ask-answer', 'ask-answer'])
        self.assertEqual(out['allowed'], {'addr': {'seq': 2, 'tab': '+3', 'url': 'https://tender.example.org/n'},
                                          'view': ''})
        self.assertEqual(out['allowedAgain'], out['allowed']['addr'])
        self.assertEqual(out['closed'], [['tax', 2], ['+1', 5], ['+3', None]])

    def test_words_open_duckduckgo_and_ours_never_go_there(self):
        """Owner, 27 December 2026: "lets go with 'a' / when she type gst portal, load the duckduckgo results
        automatically with gst portal as the string"; what is never sent to it (coordinator, 27 December 2026)."""
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'search.js'
            path.write_text(harness(SEARCH_SCENARIO), encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXT / 'background.js'), 'search'], capture_output=True,
                                  text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(out['words'], {'reply': {'ok': True}, 'url': 'https://html.duckduckgo.com/html/?q=gst%20portal',
                                        'view': '', 'text': '', 'addr': 'https://html.duckduckgo.com/html/?q=gst%20portal'})
        self.assertEqual(out['oneWord']['url'], 'https://html.duckduckgo.com/html/?q=weather')
        for text, got in out['refused'].items():
            self.assertEqual(got, 'not searched', text)
        self.assertEqual(len(out['refused']), 19)
        self.assertEqual(out['listedResult'], 'https://www.tax.example.org/forms')
        self.assertEqual(out['unlistedResult'], 'chrome-extension://x/blocked.html#u=https%3A%2F%2Ftender.example.org'
                                                '%2Fa%3Fb%3D1&f=https%3A%2F%2Fhtml.duckduckgo.com%2F')   # the host only
        self.assertEqual(out['badResult'], {'url': out['unlistedResult'], 'back': True},
                         'not a result of http or https: not followed, back to the results')
        self.assertEqual(out['removed']['reply'], {'ok': False}, 'not on the list: "This is not a website address."')

    def test_what_is_typed_reads_as_the_shared_table(self):
        background = (EXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn('const MACHINE_WORDS = %s;' % json.dumps(TYPED_MACHINES).replace('"', "'"), background)
        private = background[background.index('const PRIVATE_SUFFIXES = ['):]
        private = private[private.index('['):private.index('];') + 1]
        self.assertEqual(json.loads(private.replace("'", '"')), TYPED_PRIVATE, "the table's `private` list")
        cases = TYPED + TYPED_MORE
        scenario = TYPED_SCENARIO.replace('OURS', json.dumps(TYPED_OURS)).replace(
            'CASES', json.dumps([[a] for a, _ in cases], ensure_ascii=False))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'typed.js'
            path.write_text(harness(scenario), encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXT / 'background.js'), 'typed'], capture_output=True,
                                  text=True, timeout=120, encoding='utf-8')
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        got = json.loads(done.stdout.strip().splitlines()[-1])
        wrong = [(text[:40], want[:40], have[:40]) for (text, want), have in zip(cases, got) if want != have]
        self.assertEqual(wrong, [])
        self.assertEqual(len(got), len(cases))

    def test_the_review_of_27_december(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'review.js'
            path.write_text(harness(REVIEW_SCENARIO), encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXT / 'background.js'), 'review'], capture_output=True,
                                  text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual((out['fromSite'], out['fromSiteAsk'], out['plusAfter']), ({'ok': False}, {'ok': False}, 0))
        self.assertEqual((out['waiting'], out['afterRefused']), ('', 'blocked'), 'never an empty + tab')
        self.assertEqual((out['desk'], out['wentBack']), ('/app/todo', True), 'a result that is the Desk opens there')
        self.assertTrue(out['blocked'])
        self.assertEqual(out['back'], out['results'], '"Back": the last allowed page, never the refused one')
        background = (EXT / 'background.js').read_text(encoding='utf-8')
        # the strip's long words are cleared after use, and a + tab whose window never came gets our page back
        self.assertIn('if (st.addr && st.addr.seq === seq) { st.addr = null; save(); }', background)
        self.assertIn('if (st.desk && st.desk.seq === seq) { st.desk = null; save(); }', background)
        self.assertIn("if (now && now.win === null && now.view === '' && now.url === entry.url) { now.view = 'blocked';",
                      background)
        tabs = (EXT / 'tabs.js').read_text(encoding='utf-8')
        self.assertIn('const TITLE_LONG_MAX = 3000;', tabs)
        self.assertIn("name.textContent = t.host || 'New tab';", tabs)
        page = (EXT / 'blocked.js').read_text(encoding='utf-8')
        self.assertIn("{send, cancel, open, back: () => send({cmd: 'blocked-back'})}", page)
        self.assertIn('if (info.from && hooks.back) {', page)

    def test_a_site_off_the_list_closes_and_a_desk_command_opens_nowhere(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'gone.js'
            path.write_text(harness(GONE_SCENARIO), encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXT / 'background.js'), 'gone'], capture_output=True,
                                  text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(out['cmdLink'], {'open': False, 'desk': None})
        self.assertEqual(out['cmdNav'], {'back': True, 'page': 'https://www.tax.example.org/x', 'desk': None})
        self.assertEqual(out['after'], [], 'the site and the + tab that went on to it both closed')
        self.assertIn(2, out['closedWins'])
        self.assertIn(7, out['closedWins'])

    def test_the_extension_knows_our_own_names(self):
        s = web.settings()
        ext = json.loads(web.tcsettings.files(s)['usr/share/thinclient/web-extension/sites.json'][0])
        self.assertEqual(ext['own'], web.tcsettings.company_hosts(s))
        self.assertIn(urllib.parse.urlsplit(web.DESK).hostname, ext['own'])

    def test_an_ask_never_carries_the_words(self):
        ask = tcask.clean_ask({'id': 'a' * 16, 'url': 'https://html.duckduckgo.com/html/?q=gst%20portal',
                               'from_url': 'https://html.duckduckgo.com/html/?q=tax', 'reason': 'work'})
        self.assertEqual((ask['url'], ask['from_url']), ('https://html.duckduckgo.com/', 'https://html.duckduckgo.com/'))
        background = (EXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn("const from = withoutWords(typeof msg.from === 'string'", background)
        self.assertIn("const url = withoutWords(typeof msg.url === 'string'", background)
        # the search's pictures and counter are never reported as refused websites
        self.assertIn("if (host === 'duckduckgo.com' || host.endswith('.duckduckgo.com')) return;".replace(
            'endswith', 'endsWith'), background)

    def test_the_words_are_never_logged(self):
        ctl = (RFS / 'usr/local/sbin/thinclient-web-ctl').read_text(encoding='utf-8')
        self.assertIn("log(f'address: a typed address opens in its own tab ({tcask.host_of(clean)})')", ctl)
        background = (EXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn("const SEARCH_URL = 'https://html.duckduckgo.com/html/';", background)
        self.assertNotIn('console.log', background)

    def test_the_texts_are_the_agreed_ones_and_the_answers_map_to_them(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {document: {getElementById: () => null}, globalThis: {}, URL, URLSearchParams};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const b = ctx.tcBlocked;
const cases = [{state: 'sent'}, {state: 'waiting'}, {state: 'never'}, {state: 'allowed'}, {error: 'too_many'},
  {error: 'not_address'}, {error: 'no_reason'}, {result: 'failed'}, {result: 'unknown'}, {result: 'unsure'}, null];
console.log(JSON.stringify({texts: b.TEXTS, mapped: cases.map(b.textFor),
  never: [b.never('https://mail.example.com/x', ['example.com']), b.never('https://example.org/', ['example.com'])]}));
"""
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'texts.js'
            path.write_text(script, encoding='utf-8')
            done = subprocess.run(['node', str(path), str(EXT / 'blocked.js')], capture_output=True, text=True,
                                  timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[:800])
        out = json.loads(done.stdout)
        for key, text in AGREED.items():
            self.assertEqual(out['texts'][key], text)
        # every text is agreed: none is left waiting for the owner
        self.assertEqual({k: v for k, v in out['texts'].items() if k not in AGREED}, {})
        page = (EXT / 'blocked.js').read_text(encoding='utf-8')
        self.assertNotIn('TODO', page)
        self.assertIn("note.textContent = reply && reply.ok === false ? TEXTS.notReadable : '';", page)
        # as the Desk does (p198/v4 askAnswer): not_address counts as never; allowed opens the site (no text)
        # failed (certain nothing was kept) and unsure (it went out, no answer in 20 seconds) have their sentences
        self.assertEqual(out['mapped'], [AGREED['sent'], AGREED['sent'], AGREED['never'], '', AGREED['tooMany'],
                                         AGREED['never'], '', AGREED['failed'], '', AGREED['unsure'], ''])
        page = (EXT / 'blocked.js').read_text(encoding='utf-8')
        self.assertIn("if (answer && answer.state === 'allowed') { hooks.open(info.url); return; }", page)
        self.assertIn('location.replace(address)', page)
        self.assertEqual(out['never'], [True, False])


class CertainOrUnsure(unittest.TestCase):
    """Coordinator, 27 December 2026 (as the Windows client and the Desk do): "Could not send. Nothing was sent. Please
    try again." only when it is certain nothing was kept; when the ask went out and no answer came, no sentence."""
    ASK = TheWayToTheErp.ASK
    post = TheWayToTheErp.post

    def http(self, code, error=None):
        body = json.dumps({'message': {'ok': False, 'error': error}}).encode() if error else b'<html>bad gateway</html>'
        return urllib.error.HTTPError('u', code, 'x', {}, io.BytesIO(body))

    def test_certain_nothing_was_kept(self):
        import socket
        import ssl
        for error in (urllib.error.URLError(ConnectionRefusedError(111, 'refused')),
                      urllib.error.URLError(socket.gaierror(-2, 'Name or service not known')),
                      urllib.error.URLError(OSError(101, 'Network is unreachable')),
                      urllib.error.URLError(TimeoutError('timed out')),        # the connect timed out: nothing sent
                      urllib.error.URLError(ssl.SSLError('handshake')),
                      self.http(500), self.http(500, 'failed'), self.http(429), self.http(403, 'tc_session_ended'),
                      self.http(503, 'ws_unavailable')):
            self.assertEqual(self.post(error=error)[0], {'result': 'failed'}, repr(error))
        self.assertEqual(tcask.post('https://erp.example.com', '', self.ASK), {'result': 'failed'}, 'no ticket')

    def test_not_certain(self):
        for error in (TimeoutError('read timed out'), ConnectionResetError(104, 'reset'), self.http(502),
                      self.http(504), self.http(503), self.http(501), self.http(400)):
            self.assertEqual(self.post(error=error)[0], {'result': 'unsure'}, repr(error))

    def test_an_answer_that_does_not_come_whole_is_unsure(self):
        class Cut(Answer):
            def read(self, *_):
                raise TimeoutError('read timed out')
        got = tcask.post('https://erp.example.com', 't', self.ASK, opener=lambda r, timeout: Cut())
        self.assertEqual(got, {'result': 'unsure'})
        got = tcask.post('https://erp.example.com', 't', self.ASK, opener=lambda r, timeout: Answer(b'not json'))
        self.assertEqual(got, {'result': 'unsure'})

    def test_the_page_waits_20_seconds_then_shows_the_question_again(self):
        background = (EXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn("if (tries >= ASK_WAIT_SECONDS) { reply({result: 'unsure'}); return; }", background)
        self.assertIn('const ASK_WAIT_SECONDS = 20;', background)
        page = (EXT / 'blocked.js').read_text(encoding='utf-8')
        # the failed sentence stands under the question; nothing replaces the question for failed or unsure
        self.assertIn("if (text && text !== TEXTS.failed && text !== TEXTS.unsure) { only(box, text); return; }",
                      page)
        self.assertIn("note.textContent = text;", page)


class ThePages(unittest.TestCase):
    def test_text_only_no_inline_script_and_the_plus_at_the_end_of_the_row(self):
        for name in ('blocked.js', 'tabs.js'):
            page = (EXT / name).read_text(encoding='utf-8')
            self.assertNotIn('innerHTML', page)
            self.assertNotIn('insertAdjacentHTML', page)
        for name in ('blocked.html', 'tabs.html'):
            html = (EXT / name).read_text(encoding='utf-8')
            self.assertNotIn('<script>', html)
            self.assertIn('<script src="keys.js"></script>', html)
            self.assertIn('<script src="blocked.js"></script>', html)
        tabs = (EXT / 'tabs.js').read_text(encoding='utf-8')
        self.assertIn("plus.textContent = '+';\n    strip.append(plus);", tabs, 'the + is the last thing in the row')
        self.assertIn("input.maxLength = 2000;", (EXT / 'blocked.js').read_text(encoding='utf-8'))
        self.assertIn("const REASON_MAX = 300;", (EXT / 'blocked.js').read_text(encoding='utf-8'))
        # the hint in one place only
        hint = AGREED['hint']
        self.assertEqual(sum((EXT / n).read_text(encoding='utf-8').count(hint) for n in os.listdir(EXT)
                             if n.endswith(('.js', '.html'))), 1)

    def test_the_guides_carry_the_texts_and_the_decision(self):
        guide = GUIDE.read_text(encoding='utf-8')
        web_guide = WEB_GUIDE.read_text(encoding='utf-8')
        decisions = (web.ROOT / 'docs/decisions.md').read_text(encoding='utf-8')
        for text in AGREED.values():
            self.assertIn(text, guide)
        for word in ('ask_from_pc', 'tcask.py', 'blocked.html', 'answers.json', 'asks.json'):
            self.assertIn(word, guide)
        self.assertIn('yes, build the + tab and ask admin button', web_guide)
        self.assertIn('yes, build the + tab and ask admin button', decisions)
        self.assertIn('no address bar', decisions)


if __name__ == '__main__':
    unittest.main()
