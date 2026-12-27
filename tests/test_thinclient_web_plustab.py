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
        self.assertEqual(self.post(error=OSError('down'))[0], {'result': 'failed'})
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
  await w.say({cmd: 'go', site: '+2', text: 'https://erp.example.com/desk/todo'});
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
    {id: 'x'}, r));
  out.asks = asks;
  await w.say({cmd: 'close', site: '+2'});
  out.closed = summary(w.store.st).tabs;
  console.log(JSON.stringify(out));
})();
"""


def harness():
    text = web.EXTENSION_HARNESS
    head = text[:text.index('(async () => {')]
    head = head.replace('Map, Set, Promise, JSON, Math, Array};',
                        "Map, Set, Promise, JSON, Math, Array, Uint8Array, crypto: require('crypto').webcrypto};")
    return head + PLUS_SCENARIO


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
                         ('blocked', 'https://tender.example.org/notice?id=7#top', 'tender.example.org'))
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
        self.assertEqual(out['toDesk']['path'], '/desk/todo')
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

    def test_the_texts_are_the_agreed_ones_and_the_answers_map_to_them(self):
        script = r"""
const fs = require('fs'), vm = require('vm');
const ctx = {document: {getElementById: () => null}, globalThis: {}, URL, URLSearchParams};
ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const b = ctx.tcBlocked;
const cases = [{state: 'sent'}, {state: 'waiting'}, {state: 'never'}, {state: 'allowed'}, {error: 'too_many'},
  {error: 'not_address'}, {error: 'no_reason'}, {result: 'failed'}, {result: 'unknown'}, null];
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
        # texts not agreed yet stay empty: the page stays as it was (listed in the guide as waiting for the owner)
        self.assertEqual({k: v for k, v in out['texts'].items() if k not in AGREED}, {'notReadable': ''})
        # as the Desk does (p198/v4 askAnswer): not_address counts as never; allowed opens the site (no text)
        self.assertEqual(out['mapped'], [AGREED['sent'], AGREED['sent'], AGREED['never'], '', AGREED['tooMany'],
                                         AGREED['never'], '', '', '', ''])
        page = (EXT / 'blocked.js').read_text(encoding='utf-8')
        self.assertIn("if (answer && answer.state === 'allowed') { hooks.open(info.url); return; }", page)
        self.assertIn('location.replace(address)', page)
        self.assertEqual(out['never'], [True, False])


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
