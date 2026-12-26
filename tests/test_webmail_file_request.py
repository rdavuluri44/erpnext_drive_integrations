"""The webmail's side of file requests (P397): what it asks the Desk, whom it believes and what a click then does. The
part without a screen (`overlay/lib/cloud-file-request.ts`) runs for real in Node.js; the screen's texts and its place
in the upstream files are read."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIL = ROOT / 'integrations/mail'
LIB = MAIL / 'overlay/lib/cloud-file-request.ts'
SCREEN = (MAIL / 'overlay/components/cloud-file-request.tsx').read_text(encoding='utf-8')

TRY = r'''
import assert from 'node:assert/strict';
import { clicked, deskFor } from LIB;
const DESK = 'https://erp.example.com';
function page(reply) {
  const listeners = new Set(); const sent = [];
  const win = { addEventListener: (_, l) => listeners.add(l), removeEventListener: (_, l) => listeners.delete(l) };
  win.parent = { postMessage: (m, origin) => { sent.push([m, origin]); for (const e of reply(m, win) || []) queueMicrotask(() => [...listeners].forEach((l) => l(e))); } };
  return { win, sent, listeners };
}
const good = (m, win, state) => ({ origin: DESK, source: win.parent, data: { source: 'cloud-desk', type: 'file-request', id: m.id, state } });

{ // the message, and only the Desk's own answer to this very question counts
  const p = page((m, win) => [
    { ...good(m, win, 'received'), origin: 'https://evil.example' }, { ...good(m, win, 'received'), source: {} },
    good({ id: 'another' }, win, 'received'), good(m, win, 'asked')]);
  assert.equal(await deskFor(p.win, DESK, 200).state('a@b.example'), 'asked');
  const [message, origin] = p.sent[0];
  assert.equal(origin, DESK);
  assert.deepEqual({ ...message, id: 0 }, { source: 'cloud-session', type: 'file-request', id: 0, call: 'state', message_id: 'a@b.example' });
  assert.equal(p.listeners.size, 0);
}
{ // no answer, or one we do not know: as without this feature
  assert.equal(await deskFor(page(() => []).win, DESK, 20).state('a@b.example'), null);
  assert.equal(await deskFor(page((m, win) => [good(m, win, '<b>')]).win, DESK, 200).state('a@b.example'), null);
}
const desk = (...answers) => { const asked = []; return { asked, ask: async (...a) => { asked.push(a); return answers.shift() ?? null; } }; };
const never = async () => assert.fail('no question here');
{
  const d = desk('asked');
  assert.equal(await clicked(d, 'm', 'https://we.tl/t-secret', never), 'asked');
  assert.deepEqual(d.asked, [['m', 'we.tl', false]], 'the host only, not the link');
}
assert.equal(await clicked(desk('asked_before'), 'm', 'https://we.tl/x', never), 'asked');
assert.equal(await clicked(desk('not_a_file_link'), 'm', 'https://example.org/', never), 'open');
assert.equal(await clicked(desk(null), 'm', 'https://we.tl/x', never), 'open');
assert.equal(await clicked(desk(), 'm', 'nonsense', never), 'open');
{
  const d = desk('confirm', 'asked');
  assert.equal(await clicked(d, 'm', 'https://we.tl/x', async () => true), 'asked');
  assert.deepEqual(d.asked.map((a) => a[2]), [false, true]);
}
{
  const d = desk('confirm', 'asked');
  assert.equal(await clicked(d, 'm', 'https://we.tl/x', async () => false), 'cancel');
  assert.equal(d.asked.length, 1, 'a no asks nobody');
}
assert.equal(await clicked(desk('confirm', null), 'm', 'https://we.tl/x', async () => true), 'cancel');
'''


class Webmail(unittest.TestCase):
    def test_the_asking(self):
        node = shutil.which('node')
        major = node and int(subprocess.run([node, '-p', 'process.versions.node.split(".")[0]'], capture_output=True,
                                            text=True).stdout or 0)
        if not node or major < 24:
            self.skipTest('Node.js 24 reads the TypeScript file as it is')
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'try.mjs')
            script.write_text(TRY.replace('LIB', json.dumps(LIB.as_uri())), encoding='utf-8')
            run = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_the_agreed_texts(self):
        for text in ("'We asked the sender to upload the file to us.'",
                     "'You have not written to this sender before. Ask them to upload the file to us?'",
                     "'Ask' : 'OK'", '>Cancel<'):
            self.assertIn(text, SCREEN)

    def test_only_inside_the_desk_and_only_for_the_open_mail(self):
        self.assertIn('window.self === window.top) return;', SCREEN)
        self.assertIn('if (ctx.emailId !== emailId) return undefined;', SCREEN)
        for word in ('window.open', 'fetch(', 'dangerouslySetInnerHTML'):
            self.assertNotIn(word, SCREEN + LIB.read_text(encoding='utf-8'))

    def test_it_stands_beside_the_mail_in_both_views(self):
        patches = json.loads((MAIL / 'source-patches.json').read_text(encoding='utf-8'))
        for name in ('components/email/email-viewer.tsx', 'components/email/thread-conversation-view.tsx'):
            self.assertEqual([('CloudFileRequest' in p['to'] and p['from'] in p['to']) for p in patches[name]], [True, True])


if __name__ == '__main__':
    unittest.main()
