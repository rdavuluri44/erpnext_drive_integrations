"""Desk bar items on a desk's first start (found 23 December 2026; built 24 December 2026): the Desk page asked the thin
client for "tc-info" once, before the extension had its helper or the Desk's address, and showed no calculator, clock or
version until the desk restarted. content.js now asks again until answered; background.js says "retry" while it cannot
answer yet. Both files are run in node with a fake browser."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / 'integrations/thinclient/rootfs/usr/share/thinclient/consent-extension'

# A stand-in for anything content.js touches that this test does not look at (the consent prompt's DOM).
STUB = r"""
const any = new Proxy(function () {}, {get: (t, k) => k === Symbol.toPrimitive ? () => '' : any, apply: () => any});
global.document = any;
const timers = [];
global.setTimeout = (fn, ms) => { timers.push({fn, ms}); return timers.length; };
global.clearTimeout = (id) => { if (timers[id - 1]) timers[id - 1].fn = null; };
const posted = [];
global.window = {addEventListener: () => {}, postMessage: (m) => posted.push(m)};
global.location = {origin: 'https://desk.example.org'};
global.addEventListener = () => {};
"""


def node(code):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, 't.js')
        path.write_text(code, encoding='utf-8')
        done = subprocess.run(['node', str(path)], capture_output=True, text=True, encoding='utf-8')
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout.strip().splitlines()[-1])


@unittest.skipUnless(shutil.which('node'), 'needs node')
class ContentAsksAgain(unittest.TestCase):
    def run_content(self, answers):
        """answers: what the background gives each tc-info ask in turn ('none' = no answer at all, 'error' =
        lastError). Returns the asks made, the waits before each next ask, and what was posted to the page."""
        code = STUB + r"""
const answers = %s;
let asks = 0;
const waits = [];
global.chrome = {runtime: {lastError: undefined, id: 'x', getURL: (p) => p,
  onMessage: {addListener: () => {}},
  sendMessage: (msg, cb) => {
    if (!msg || msg.type !== 'tc-info') return;
    const a = answers[asks++];
    if (a === 'none' || a === undefined) return;
    if (a === 'error') { chrome.runtime.lastError = {message: 'gone'}; cb(undefined); chrome.runtime.lastError = undefined; return; }
    cb(a);
  }}};
require('vm').runInThisContext(require('fs').readFileSync(%s, 'utf8') + '\n;globalThis.tcLook = tcLook;');   // colours.js runs first (the manifest)
require(%s);
for (let i = 0; i < 40; i++) {
  const t = timers.find((x) => x.fn);
  if (!t) break;
  const fn = t.fn; t.fn = null; waits.push(t.ms); fn();
}
console.log(JSON.stringify({asks, waits, posted: posted.filter((m) => m.type === 'thinclient-info')}));
""" % (json.dumps(answers), json.dumps(str(EXT / 'colours.js')), json.dumps(str(EXT / 'content.js')))
        return node(code)

    def test_asked_again_until_answered(self):
        out = self.run_content([{'retry': True}, {'retry': True}, 'error', {'tc_desk': '1', 'tc_version': 'v1.15'}])
        self.assertEqual(out['asks'], 4)
        self.assertEqual(out['posted'], [{'type': 'thinclient-info', 'tc_desk': '1', 'tc_version': 'v1.15'}])
        self.assertEqual([w for w in out['waits'] if w != 10000], [1000, 2000, 4000], 'the waits grow')

    def test_answered_at_once_asks_once(self):
        out = self.run_content([{'tc_desk': '', 'tc_version': 'v1.15'}])
        self.assertEqual(out['asks'], 1)
        self.assertEqual(len(out['posted']), 1)

    def test_not_the_desk_page_stops(self):
        out = self.run_content([None])
        self.assertEqual(out['asks'], 1)
        self.assertEqual(out['posted'], [])

    def test_no_answer_at_all_is_asked_again(self):
        out = self.run_content(['none', {'tc_desk': '2', 'tc_version': 'v1.15'}])
        self.assertEqual(out['asks'], 2)
        self.assertEqual(out['waits'][:2], [10000, 1000])
        self.assertEqual(out['posted'][0]['tc_desk'], '2')

    def test_the_waits_stop_growing_at_15_seconds(self):
        out = self.run_content([{'retry': True}] * 8 + [{'tc_desk': '', 'tc_version': ''}])
        self.assertEqual(out['asks'], 9)
        self.assertEqual(max(w for w in out['waits'] if w != 10000), 15000)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class BackgroundSaysRetry(unittest.TestCase):
    def ask(self, desk, port, origin):
        code = r"""
let resolveDesk;
const listeners = [];
const sent = [];
const portObj = {onMessage: {addListener: (f) => portObj.msg = f}, onDisconnect: {addListener: (f) => portObj.gone = f},
                 postMessage: (m) => sent.push(m)};
global.setTimeout = () => 0; global.setInterval = () => 0;
global.fetch = () => Promise.resolve({json: () => (%s)});
// Every other browser call background.js makes at its start: accepted and ignored.
const deep = () => new Proxy(function () {}, {get: (t, k) => k === 'then' ? undefined : deep(), apply: () => undefined});
const runtime = {onConnect: {addListener: () => {}},
                 id: 'x', getURL: (p) => p, lastError: undefined, connectNative: () => %s,
                 onMessage: {addListener: (f) => listeners.push(f)}};
global.chrome = new Proxy({runtime: new Proxy(runtime, {get: (t, k) => k in t ? t[k] : deep()})},
                          {get: (t, k) => k in t ? t[k] : deep()});
require(%s);
const replies = [];
for (const f of listeners) f({type: 'tc-info'}, {tab: {id: 1}, id: 'x', origin: %s}, (r) => replies.push(r));
setImmediate(() => setImmediate(() => {
  if (portObj.msg && sent.some((m) => m.type === 'tc-info')) portObj.msg({type: 'tc-info', tc_desk: '1', tc_version: 'v1.15'});
  console.log(JSON.stringify({replies, sent: sent.filter((m) => m.type === 'tc-info').length}));
}));
""" % (json.dumps({'desk': desk}), 'portObj' if port else 'null',
       json.dumps(str(EXT / 'background.js')), json.dumps(origin))
        return node(code)

    def test_retry_while_the_desk_address_is_not_known(self):
        out = self.ask('', True, 'https://desk.example.org')
        self.assertEqual(out['replies'], [{'retry': True}])
        self.assertEqual(out['sent'], 0)

    def test_the_desk_page_gets_its_answer(self):
        out = self.ask('https://desk.example.org/app', True, 'https://desk.example.org')
        self.assertEqual(out['replies'], [{'tc_desk': '1', 'tc_version': 'v1.15'}])

    def test_another_page_gets_nothing(self):
        out = self.ask('https://desk.example.org/app', True, 'https://other.example.org')
        self.assertEqual(out['replies'], [None])


class Text(unittest.TestCase):
    def test_a_lost_helper_tells_the_waiting_pages_to_ask_again(self):
        background = (EXT / 'background.js').read_text(encoding='utf-8')
        self.assertIn("infoWaiters.splice(0).forEach((reply) => reply({retry: true}));", background)
        self.assertIn("if (!port || !deskOrigin) { reply({retry: true}); return; }", background)


if __name__ == '__main__':
    unittest.main()
