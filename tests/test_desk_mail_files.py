"""The Desk's part of files in a mail (P182): `public/mail_files/desk.js` answers the webmail and nobody else, passes on only the
fields of its calls, and brings a file over whole, also over a line that breaks. Runs the script in Node.js with a small business
system behind it. The Files chooser of Mail (`integrations/drive/mail-picker.js`) is tried here for the part that names a place."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'erpnext_drive_integrations'
DESK = APP / 'public/mail_files/desk.js'
PICKER = ROOT / 'integrations/drive/mail-picker.js'
PAGE = (APP / 'www/place_holder.html').read_text(encoding='utf-8')

TRY = r'''
import assert from 'node:assert/strict';
import { createHash, randomBytes } from 'node:crypto';
import fs from 'node:fs';
import vm from 'node:vm';
const [desk, picker] = process.argv.slice(2), MAIL = 'https://mail.example.com', real = setTimeout;
const quick = (work, ms) => real(work, Math.min(ms, 5));

function page(answer, chat) {
  const heard = [], got = [], frame = { contentWindow: { postMessage: (m, origin) => got.push([m, origin]) } }, asked = [];
  const window = {};
  const fetch = async (url, init = {}) => { asked.push([url, init]); if (init.signal?.aborted) throw Error('stopped'); return answer(url, init); };
  vm.runInNewContext(fs.readFileSync(desk, 'utf8'), { window, fetch, addEventListener: (_, l) => heard.push(l), File, FormData, URLSearchParams, AbortController, crypto, setTimeout: quick, setInterval, clearInterval, clearTimeout,
    Object, Uint8Array, Int32Array, DataView, Map, Promise, Error });
  let origin = MAIL;
  window.deskMailFiles.attach({ mail: MAIL, frame: () => frame, origin: () => origin, csrf: () => 'token', chat });
  const say = (data, more = {}) => heard[0]({ source: frame.contentWindow, origin: MAIL, data: { source: 'cloud-session', type: 'mail-files', id: 'q1', ...data }, ...more });
  return { window, say, got, asked, away: () => { origin = 'https://other.example'; } };
}
const json = (body, ok = true) => ({ ok, json: async () => body, headers: new Headers() });

{ // our SHA-256 is SHA-256, however the pieces fall
  const { window } = page(() => json({}));
  for (const size of [0, 1, 55, 56, 63, 64, 65, 119, 1000, 70001]) {
    const bytes = randomBytes(size), digest = window.deskMailFiles.sha256();
    for (let at = 0; at < size; at += 37) digest.add(new Uint8Array(bytes.subarray(at, at + 37)));
    assert.equal(digest.hex(), createHash('sha256').update(bytes).digest('hex'), String(size));
  }
}
{ // whoever is not Mail in its own frame is not answered, and nothing is asked
  const p = page(() => json({ message: { on: false } }));
  await p.say({ call: 'limits' }, { origin: 'https://evil.example' });
  await p.say({ call: 'limits' }, { source: {} });
  await p.say({ call: 'limits', type: 'other' });
  await p.say({ call: 'limits', id: '' });
  assert.deepEqual([p.asked.length, p.got.length], [0, 0]);
  await p.say({ call: 'limits' });
  assert.deepEqual([p.got[0][0].ok, p.got[0][0].answer.on, p.got[0][1]], [true, false, MAIL]);
  assert.match(p.asked[0][0], /^\/api\/method\/erpnext_drive_integrations\.file_links\.mail_files\.limits\?$/);
  p.away(); await p.say({ call: 'limits' });
  assert.equal(p.got.length, 1, 'another page is in the frame now');
}
{ // the cards and their pictures: asked at their own place; a refusal says how long to wait
  let busy = true;
  const p = page((url) => url.endsWith('cards.cards') ? json({ message: { cards: [{ id: 'mail:x' }] } }) : busy ? json({ message: { ok: false, code: 'busy', message: 'm', wait: 4 } }, false)
    : { ok: true, headers: new Headers({ 'Content-Type': 'image/jpeg' }), blob: async () => 'the picture' });
  await p.say({ call: 'cards', args: { files: ['mail:x'], more: 1 } });
  assert.equal(p.asked[0][0], '/api/method/erpnext_drive_integrations.file_links.cards.cards');
  assert.deepEqual([JSON.parse(p.asked[0][1].body), p.asked[0][1].method, p.got[0][0].answer.cards.length], [{ files: ['mail:x'] }, 'POST', 1]);
  await p.say({ call: 'picture', args: { id: 'mail:x' } });
  assert.deepEqual([p.got[1][0].ok, p.got[1][0].code, p.got[1][0].wait], [false, 'busy', 4]);
  busy = false;
  await p.say({ call: 'picture', args: { id: 'mail:x' } });
  assert.deepEqual([p.got[2][0].ok, p.got[2][0].answer, p.asked[2][1].cache, p.asked[2][1].method], [true, 'the picture', 'no-store', 'POST']);
  assert.ok(!p.asked[2][0].includes('mail:x'), 'the id stands in no address');
}
{ // only the calls of the list, only their own fields
  const p = page(() => json({ message: { reference: 'r' } }));
  for (const call of ['start', 'finish', 'constructor', '__proto__', '../x']) { await p.say({ call }); assert.equal(p.got.at(-1)[0].code, 'not_available'); }
  assert.equal(p.asked.length, 0);
  await p.say({ call: 'prepare', args: { files: ['f'], from: 'a@b', to: 'no list', message_id: 'm', extra: 1, request_id: 'x' } });
  const [, init] = p.asked[0];
  assert.deepEqual(JSON.parse(init.body), { files: ['f'], from: 'a@b', message_id: 'm', request_id: 'x' });
  assert.deepEqual([init.method, init.headers['X-Frappe-CSRF-Token']], ['POST', 'token']);
}
{ // P17: the question about a mail to colleagues, and the letter that goes to Chat instead
  const letters = [], p = page(() => json({ message: { verdict: 'refused', message: 'm', chat_name: 'priya.k' } }), (m) => letters.push(m) > 0);
  await p.say({ call: 'check_inside', args: { from: 'a@b', to: ['c@b'], cc: [], bcc: [], subject: 'secret' } });
  assert.deepEqual([JSON.parse(p.asked[0][1].body), p.got[0][0].answer.verdict], [{ from: 'a@b', to: ['c@b'], cc: [], bcc: [] }, 'refused']);
  await p.say({ call: 'to_chat', args: { name: 'priya.k', text: 'Hello', files: true, more: 1 } });
  await p.say({ call: 'to_chat', args: { name: '@evil:x', text: 7 } });
  assert.deepEqual(letters.map((l) => ({ ...l })), [{ name: 'priya.k', text: 'Hello', files: true }, { name: '', text: '7', files: false }]);
  assert.deepEqual([p.got[1][0].ok, p.asked.length], [true, 1], 'the words are not sent anywhere');
  const none = page(() => json({}), () => false);
  await none.say({ call: 'to_chat', args: { text: 'x' } });
  assert.equal(none.got[0][0].code, 'not_available');
}
{ // a refusal keeps the business system's own words; a fault has none
  const p = page(() => json({ message: { ok: false, code: 'file_not_found', message: 'A file is no longer there.', files: ['f1'] } }, false));
  await p.say({ call: 'prepare', args: {} });
  assert.deepEqual({ ...p.got[0][0], files: [...p.got[0][0].files] }, { source: 'cloud-desk', type: 'mail-files', id: 'q1', ok: false, code: 'file_not_found', message: 'A file is no longer there.', files: ['f1'] });
  const broken = page(() => ({ ok: false, json: async () => { throw Error('html'); } }));
  await broken.say({ call: 'sending', args: { reference: 'r' } });
  assert.deepEqual([broken.asked[0][1].method, /\?/.test(broken.asked[0][0])], ['POST', false], 'nor does the reference');
  assert.deepEqual([broken.got[0][0].code, broken.got[0][0].message, broken.asked.length], ['no_answer', '', 1]);
}
{ // a file comes over whole: one piece is lost on the way, and of one only the answer
  const bytes = randomBytes(2500), kept = []; let tries = 0, size = 0;
  const p = page(async (url, init) => {
    if (url.endsWith('.start')) { assert.deepEqual([JSON.parse(init.body).name, JSON.parse(init.body).size], ['a.pdf', 2500]); return json({ message: { file: 'f1', part_bytes: 1000, received: 0 } }); }
    if (url.endsWith('.part')) {
      const at = Number(init.body.get('start')), piece = Buffer.from(await init.body.get('part').arrayBuffer()); tries++;
      if (tries === 1) throw Error('line');
      if (at !== size) return json({ message: { ok: false, code: 'part_invalid', received: size } }, false);
      kept.push(piece); size += piece.length;
      if (tries === 3) throw Error('line');
      return json({ message: { file: 'f1', received: size } });
    }
    const sha = createHash('sha256').update(Buffer.concat(kept)).digest('hex');
    assert.equal(JSON.parse(init.body).sha256, sha);
    return json({ message: { file: 'f1', ready: true } });
  });
  await p.say({ call: 'upload', file: new File([bytes], 'a.pdf') });
  assert.deepEqual(Buffer.concat(kept), bytes);
  const last = p.got.at(-1)[0];
  assert.deepEqual([last.ok, last.answer.file, p.got.slice(0, -1).map(([m]) => m.sent)], [true, 'f1', [1000, 2000, 2500]]);
}
{ // no file at all, and one that is taken out while it comes over
  const p = page(async (url) => (url.endsWith('.start') ? json({ message: { file: 'f1', part_bytes: 10, received: 0 } }) : new Promise((done) => real(() => done(json({ message: { received: 10 } })), 20))));
  await p.say({ call: 'upload', file: 'x' }); assert.equal(p.got[0][0].code, 'file_not_found');
  const work = p.say({ id: 'q2', call: 'upload', file: new File([randomBytes(50)], 'a') });
  await p.say({ id: 'q2', call: 'stop' }); await work;
  assert.equal(p.got.at(-1)[0].code, 'stopped');
}
{ // a file is only what comes as a download
  const id = 'q'.repeat(43), file = { ok: true, headers: new Headers({ 'Content-Disposition': 'attachment; filename="a"' }), blob: async () => new Blob(['x']) };
  const p = page((url) => (url.endsWith('.received') ? { ...json({ message: { ok: false, code: 'link_ended' } }, false), headers: new Headers() } : file));
  await p.say({ call: 'open', args: { file: 'f1' } }); assert.equal(await p.got[0][0].answer.text(), 'x');
  await p.say({ call: 'open', args: { inside: id } }); assert.equal(p.got[1][0].code, 'file_not_found');
  await p.say({ call: 'open', args: { inside: '../../evil' } }); assert.equal(p.asked.length, 2);
  const q = page(() => file);
  await q.say({ call: 'open', args: { inside: id } }); assert.equal(await q.got[0][0].answer.text(), 'x');
  for (const [url, init] of q.asked) { assert.ok(!url.includes(id), 'the id opens the file: it stands in no address'); assert.deepEqual([init.method, JSON.parse(init.body)], ['POST', { id }]); }
}

/** The Files chooser with a Mail window that answers as told. */
async function chosen(size, mail) {
  const said = [], listeners = [], nonce = '0b7c2a8e-3f1d-4c6b-9a2e-5d4f8e1c7b30', store = new Map(), window = { name: '' };
  window.opener = { postMessage: (m) => { said.push(m); for (const name of m.name === 'office-picker:place' ? mail : []) queueMicrotask(() => listeners.forEach((l) => l({ origin: MAIL, source: window.opener, data: { nonce, ...name } }))); } };
  window.addEventListener = (_, l) => listeners.push(l);
  const keep = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k) };
  const user = { getItem: () => JSON.stringify({ access_token: 't', expires_at: Date.now() / 1000 + 900 }) };
  vm.runInNewContext(fs.readFileSync(picker, 'utf8'), { window, location: { search: '?office-mail-picker=' + nonce, origin: 'https://drive.example.com' }, sessionStorage: keep, localStorage: user, URLSearchParams, URL, Date, JSON, Number, Error, Math, Promise,
    setTimeout: quick, clearTimeout, encodeURIComponent, decodeURIComponent, fetch: async (url) => (url === '/config.json' ? json({ openIdConnect: {} }) : { ok: true, headers: new Headers(), blob: async () => new Blob(['abc']) }) });
  for (const l of [...listeners]) await Promise.race([l({ origin: 'https://drive.example.com', source: window, data: { name: 'owncloud-embed:file-pick', data: { resource: { size, name: 'Plan.pdf', webDavPath: '/spaces/s$1/A%20b/Plan.pdf' } } } }), new Promise((d) => real(d, 60))]);
  return said;
}
{
  const named = await chosen(5, [{ name: 'office-picker:heard' }]);
  assert.deepEqual([named.length, named[0].space, named[0].path], [1, 's$1', 'A b/Plan.pdf']);
  const asked = await chosen(40e6, [{ name: 'office-picker:heard' }, { name: 'office-picker:send', most: 100e6 }]);
  assert.deepEqual([asked[1].name, asked[1].file.size, asked[1].bytes], ['office-picker:file', 3, undefined]);
  const old = await chosen(5, []);
  assert.deepEqual([old[1].name, old[1].bytes.byteLength], ['office-picker:file', 3], 'an older Mail gets what it knows');
  assert.equal((await chosen(40e6, []))[1].name, 'office-picker:error');
}
'''


class Desk(unittest.TestCase):
    def test_the_desk_and_the_chooser(self):
        node = shutil.which('node')
        version = subprocess.run([node, '--version'], capture_output=True, text=True).stdout if node else ''
        if not version or int(re.match(r'v(\d+)', version)[1]) < 22:
            self.skipTest('needs Node.js 22')
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'try.mjs'
            script.write_text(TRY, encoding='utf-8')
            done = subprocess.run([node, str(script), str(DESK), str(PICKER)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])

    def test_the_page_hands_it_mails_frame_only(self):
        self.assertEqual(PAGE.count('/assets/erpnext_drive_integrations/mail_files/desk.js'), 1)
        self.assertIn("deskMailFiles?.attach({mail:'https://mail.example.com',frame:()=>frames.get('mail')", PAGE)


if __name__ == '__main__':
    unittest.main()
