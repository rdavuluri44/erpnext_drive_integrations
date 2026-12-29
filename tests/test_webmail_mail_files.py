"""The webmail's side of files in a mail (P182; docs/guides/files-and-links.md, section 7). `overlay/lib/cloud-mail-files.ts` runs
for real in Node.js against a small mail server and a small business system; the whole client with upstream's own code is tried by
`integrations/mail/trial/cloud-mail-client.test.ts` on GitHub."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIL = ROOT / 'integrations/mail'
LIB = MAIL / 'overlay/lib/cloud-mail-files.ts'
CLIENT = (MAIL / 'overlay/lib/cloud-mail-client.ts').read_text(encoding='utf-8')
COMPOSER = (MAIL / 'overlay/components/email/email-composer.tsx').read_text(encoding='utf-8')

TRY = r'''
import assert from 'node:assert/strict';
import * as lib from LIB;
const DESK = 'https://erp.example.com';
const ANNA = 'anna@out.example', BEN = 'ben@out.example', OWN = 'us@example.com';
const PLAN = { blobId: 'cloud-file:f1', name: 'Plan – 1.pdf', type: 'application/pdf', size: 2048 };

/** Both servers of one sending. `takes(people, n)` says what the mail server does with the n-th hand-over. */
function world({ lists = [[ANNA], [BEN]], takes = () => 'yes', hold = 30, prepare, states = {}, cancel = () => true, left = hold } = {}) {
  let clock = 0, n = 0;
  const log = [], told = [], asks = [...(states.asks ?? [])], given = [], stored = [], waited = [], state = new Map(lists.map((l) => [l.join(), 'open']));
  const road = {
    now: () => clock, sleep: async (ms) => { clock += ms; waited.push(ms); }, room: async () => { log.push('room'); },
    desk: { call: async (name, args) => {
      if (name === 'prepare') { given.push(args); if (prepare) throw prepare; return { reference: 'ref', header: 'X-Cloud-Files', text: 'Plan – 1.pdf (2 KB)', html: '<div data-mail-files="ref"><p data-mail-file="f1">Plan – 1.pdf (2 KB)</p></div>', hand_overs: lists.map((recipients) => ({ recipients })), hold_seconds: Math.max(hold, Number(args.hold_for ?? 0)) }; }
      if (name === 'outcome') { told.push([args.result, args.missing ?? []]); return { code: 'done' }; }
      if (name === 'sending') { const next = states.answers?.shift(); if (next === null) throw new lib.Refusal('no_answer', 'x'); if (next) for (const [k, v] of Object.entries(next)) state.set(k, v);
        return { hold_left: left, state: states.ended ? 'ended' : 'open', hand_overs: lists.map((recipients) => ({ recipients, state: state.get(recipients.join()) })) }; }
      assert.fail(name);
    } },
    request: async (calls) => {
      const [name, args] = calls[0];
      if (name === 'Identity/get') return { methodResponses: [[name, { list: [{ id: 'i1', email: OWN }] }, '0']] };
      if (name === 'Email/set' && args.create) { stored.push(Object.values(args.create)[0]); return { methodResponses: [[name, { created: { [Object.keys(args.create)[0]]: { id: 'm1' } } }, '0']] }; }
      if (name === 'Email/set') { log.push(args.update ? 'filed' : 'destroyed'); return { methodResponses: [[name, { updated: { m1: null } }, '2']] }; }
      if (name === 'EmailSubmission/get') { log.push('ask ' + args.ids[0]); const undoStatus = asks.shift() ?? 'final'; if (undoStatus === 'lost') throw new Error('network'); return { methodResponses: [[name, { list: [{ id: args.ids[0], undoStatus }] }, '0']] }; }
      if (args.update) { const id = Object.keys(args.update)[0], ok = cancel(id); if (ok === 'lost') { log.push('no answer ' + id); throw new Error('network'); } log.push((ok ? 'cancel ' : 'too late ') + id); return { methodResponses: [[name, ok ? { updated: { [id]: null } } : { notUpdated: { [id]: { type: 'cannotUnsend' } } }, '0']] }; }
      const people = args.create['1'].envelope.rcptTo.map((r) => r.email), what = takes(people, n++);
      log.push('to ' + people.join());
      assert.equal(Object.keys(args.create).length, 1, 'one in each request');
      assert.deepEqual([args.create['1'].emailId, args.create['1'].envelope.mailFrom.email], ['m1', OWN]);
      if (what === 'lost') throw new Error('network');
      if (what === 'yes') { state.set(people.join(), 'sent'); return { methodResponses: [[name, { created: { 1: { id: 's' + n, sendAt: 'then' } } }, '1']] }; }
      return { methodResponses: [[name, { notCreated: { 1: what === 'full' ? { type: 'overQuota' } : { type: 'forbiddenToSend', description: 'Server rejected DATA: ' + what } } }, '1']] };
    },
  };
  return { road, log, told, given, stored, waited, clock: () => clock };
}
const calls = (more = {}, hand = {}) => [
  ['Email/set', { accountId: 'a', create: { 'send-1': { from: [{ email: OWN }], to: [{ email: ANNA }], bcc: [{ email: BEN }], subject: 'S', messageId: ['m@x'], keywords: { $draft: true },
    bodyValues: { text: { value: 'Hello' }, html: { value: '<html><body><p>Hello</p></body></html>' } }, textBody: [{ partId: 'text', type: 'text/plain' }], htmlBody: [{ partId: 'html', type: 'text/html' }], ...more } } }, '0'],
  ['EmailSubmission/set', { accountId: 'a', create: { 1: { emailId: '#send-1', identityId: 'i1', ...hand } }, onSuccessUpdateEmail: { '#1': { mailboxIds: { sent: true }, 'keywords/$draft': null } } }, '1'],
  ['EmailSubmission/get', { accountId: 'a', ids: ['#1'] }, 'deliveryStatus']];
const find = (r, name) => r.methodResponses.find(([n]) => n === name)?.[1];
const failed = (r) => find(r, 'EmailSubmission/set').notCreated['1'].description;

{ // the ordinary case: stored once, handed over once for each, then filed
  const w = world(), r = await lib.sendWithFiles(w.road, calls(), [PLAN, { ...PLAN, blobId: 'cloud-inside:' + 'q'.repeat(43) }]);
  assert.deepEqual(w.log, ['to ' + ANNA, 'to ' + BEN, 'filed']);
  assert.deepEqual(w.told, [['sent', []]]);
  const { request_id, ...asked } = w.given[0];
  assert.ok(request_id);
  assert.deepEqual(asked, { files: ['f1'], from: OWN, to: [ANNA], cc: [], bcc: [BEN], message_id: 'm@x', inside_links: ['/received-file?id=' + 'q'.repeat(43)] });
  assert.equal(w.stored.length, 1);
  const mail = w.stored[0];
  assert.equal(mail.bodyValues.text.value, 'Hello\n\nPlan – 1.pdf (2 KB)');
  assert.match(mail.bodyValues.html.value, /<p>Hello<\/p><div data-mail-files="ref">.*<\/div><\/body><\/html>$/);
  assert.deepEqual([mail['header:X-Cloud-Files:asText'], mail['header:X-Cloud-Inside-Links:asText'], mail.attachments], ['ref', 'checked', undefined]);
  assert.equal(find(r, 'EmailSubmission/set').created['1'].id, 's1');
  assert.deepEqual(Object.values(find(r, 'EmailSubmission/get').list[0].deliveryStatus).map((s) => s.delivered), ['queued', 'queued']);
}
{ // refused before anything goes out: nothing is stored, and the person reads which file
  const w = world({ prepare: new lib.Refusal('file_not_found', 'A file is no longer there. Attach it again.', ['f1']) });
  await assert.rejects(lib.sendWithFiles(w.road, calls(), [PLAN]), /Attach it again\. \(Plan – 1\.pdf\)$/);
  assert.deepEqual([w.log, w.stored.length, w.told], [[], 0, []]);
}
{ // the first is refused: not sent, and the server's words stay with us
  const w = world({ takes: () => '554 infected' }), r = await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.equal(failed(r), lib.TEXTS.virus);
  assert.deepEqual([w.log, w.told], [['to ' + ANNA], [['not_sent', []]]]);
}
{ // the second is refused while the first is held: both are taken back, nobody has it
  const w = world({ takes: (_, n) => (n ? '451 later' : 'yes') }), r = await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.equal(failed(r), lib.TEXTS.later);
  assert.deepEqual([w.log, w.told], [['to ' + ANNA, 'to ' + BEN, 'cancel s1'], [['not_sent', []]]]);
}
{ // the first has left already: only forward, and the person is told who did not get it
  const w = world({ takes: (_, n) => (n ? '554 refused' : 'yes'), cancel: () => false }), r = await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.deepEqual([w.log, w.told], [['to ' + ANNA, 'to ' + BEN, 'too late s1', 'ask s1', 'filed'], [['partly', [BEN]]]]);
  assert.equal(find(r, 'EmailSubmission/get').list[0].deliveryStatus[BEN].delivered, 'no');
}
{ // no answer to the taking back: the mail server is asked until it says so, and never guessed
  const again = (states, cancel) => world({ takes: (_, n) => (n ? '554 refused' : 'yes'), cancel, states });
  let w = again({ asks: ['lost', 'canceled'] }, () => 'lost'), r = await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.equal(failed(r), lib.TEXTS.refused);
  assert.deepEqual([w.log.slice(2), w.told], [['no answer s1', 'ask s1', 'no answer s1', 'ask s1'], [['not_sent', []]]]);
  w = again({ asks: ['final'] }, () => 'lost'); await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.deepEqual(w.told, [['partly', [BEN]]], 'it had left: not called "not sent"');
  let n = 0; w = again({ asks: ['pending'] }, () => (n++ ? true : 'lost')); await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.deepEqual([w.log.slice(2), w.told], [['no answer s1', 'ask s1', 'cancel s1'], [['not_sent', []]]]);
}
{ // one of three has it for good: who was just taken out gets it again
  const C = 'cy@out.example', w = world({ lists: [[ANNA], [BEN], [C]], takes: (_, n) => (n === 2 ? '554 refused' : 'yes'), cancel: (id) => id === 's2' });
  await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.deepEqual(w.log, ['to ' + ANNA, 'to ' + BEN, 'to ' + C, 'too late s1', 'cancel s2', 'ask s1', 'to ' + BEN, 'filed']);
  assert.deepEqual(w.told, [['partly', [C]]]);
}
{ // the answer is lost and the mail left: it is never handed over again
  const w = world({ takes: (_, n) => (n ? 'yes' : 'lost'), states: { answers: [null, { [ANNA]: 'waiting' }, { [ANNA]: 'sent' }] } });
  await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.deepEqual([w.log, w.told], [['to ' + ANNA, 'to ' + BEN, 'filed'], [['sent', []]]]);
}
{ // the answer is lost and it never arrived there: again, but not before 180 seconds
  const w = world({ lists: [[ANNA]], takes: (_, n) => (n ? 'yes' : 'lost') });
  await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.deepEqual(w.log, ['to ' + ANNA, 'to ' + ANNA, 'filed']);
  assert.ok(w.clock() > 180000);
}
{ // the answer is lost and it did not leave
  const w = world({ lists: [[ANNA]], takes: () => 'lost', states: { answers: [{ [ANNA]: 'not_sent' }] } }), r = await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.equal(failed(r), lib.TEXTS.later);
  assert.deepEqual([w.log, w.told], [['to ' + ANNA], [['not_sent', []]]]);
}
{ // too many records: room is made once
  const w = world({ lists: [[ANNA]], takes: (_, n) => (n ? 'yes' : 'full') });
  await lib.sendWithFiles(w.road, calls(), [PLAN]);
  assert.deepEqual(w.log, ['to ' + ANNA, 'room', 'to ' + ANNA, 'filed']);
}
{ // a mail for later is held for everybody that long, and is not told as sent
  const w = world(), holds = [], request = w.road.request;
  w.road.request = async (c) => { if (c[0][1].create?.['1']) holds.push(c[0][1].create['1'].envelope.mailFrom.parameters); return request(c); };
  await lib.sendWithFiles(w.road, calls({}, { envelope: { mailFrom: { email: OWN, parameters: { HOLDFOR: '3600' } }, rcptTo: [] } }), [PLAN]);
  assert.deepEqual([holds, w.told, w.given[0].hold_for], [[{ HOLDFOR: '3600' }, { HOLDFOR: '3600' }], [], '3600']);
}
{ // a mail in plain text
  const w = world(); await lib.sendWithFiles(w.road, calls({ bodyValues: { 1: { value: 'Hi' } }, textBody: [{ partId: '1', type: 'text/plain' }], htmlBody: undefined }), [PLAN]);
  assert.equal(w.stored[0].bodyValues['1'].value, 'Hi\n\nPlan – 1.pdf (2 KB)');
}

const left = { emailId: 'm1', accountId: 'a', submissions: 'a', reference: 'ref', from: OWN, identityId: 'i1', subject: 'S', sent: { mailboxIds: { sent: true } } };
{ // after a stop: nobody has it
  const w = world(); assert.equal(await lib.goOn(w.road, left), 'none'); assert.deepEqual([w.log, w.told], [[], [['not_sent', []]]]);
}
{ // one has it: only the other gets it now
  const w = world({ states: { answers: [{ [ANNA]: 'sent' }] } }); assert.deepEqual(await lib.goOn(w.road, left), { missing: [] });
  assert.deepEqual([w.log, w.told], [['to ' + BEN, 'filed'], [['sent', []]]]);
}
{ // sent later: who still gets it after a stop gets it at the time it was meant for
  const w = world({ states: { answers: [{ [ANNA]: 'sent' }] }, left: 5000 }), holds = [], request = w.road.request;
  w.road.request = async (c) => { if (c[0][1].create?.['1']) holds.push(c[0][1].create['1'].envelope.mailFrom.parameters.HOLDFOR); return request(c); };
  await lib.goOn(w.road, left); assert.deepEqual(holds, ['5000']);
}
{ // one has it and the other was refused before the stop: never the same mail again
  const w = world({ states: { answers: [{ [ANNA]: 'sent', [BEN]: 'not_sent' }] } }); assert.deepEqual(await lib.goOn(w.road, left), { missing: [BEN] });
  assert.deepEqual([w.log, w.told], [['filed'], [['partly', [BEN]]]]);
}
{ const w = world({ states: { ended: true } }); assert.equal(await lib.goOn(w.road, left), null); assert.deepEqual(w.log, []); }
{ const w = world({ states: { answers: [null] } }); assert.equal(await lib.goOn(w.road, left), null); assert.deepEqual([w.log, w.told], [[], []]); }

{ // a draft: the names in a header, and back
  const word = lib.draftHeader([PLAN, { ...PLAN, blobId: 'real' }]);
  assert.match(word, /^[A-Za-z0-9_-]+$/);
  assert.deepEqual(lib.readDraftHeader('x ' + word + '\r\n ' + word.slice(3)), [{ ...PLAN, disposition: 'attachment' }]);
  const mail = { headers: { 'x-cloud-draft-files': word }, attachments: [{ blobId: 'real', name: 'a', type: 'b', size: 1 }], bodyValues: { 1: { value: 'Hi\n\nPlan – 1.pdf (2 KB)' } } };
  assert.deepEqual(lib.withFiles(mail).attachments.map((a) => a.blobId), ['real', 'cloud-file:f1']);
  assert.equal(lib.withFiles(mail).bodyValues['1'].value, mail.bodyValues['1'].value, 'the person typed it');
  const sent = { ...mail, headers: { ...mail.headers, 'X-Cloud-Files': 'ref' } };
  assert.equal(lib.withFiles(sent).bodyValues['1'].value, 'Hi');
  assert.equal(lib.withFiles({ ...sent, bodyValues: { 2: { value: '<p>Hi</p><div data-mail-files="ref"><p>x</p></div></body>' } } }).bodyValues['2'].value, '<p>Hi</p></body>');
  const arrived = { ...sent, headers: { ...sent.headers, Received: 'from somebody' } };
  assert.equal(lib.withFiles(arrived), arrived, 'a stranger puts no file into a mail that arrived');
}

function page(reply) {
  const listeners = new Set(), sent = [];
  const win = { addEventListener: (_, l) => listeners.add(l), removeEventListener: (_, l) => listeners.delete(l) };
  win.parent = { postMessage: (m, origin) => { sent.push([m, origin]); for (const e of reply(m, win) || []) queueMicrotask(() => [...listeners].forEach((l) => l(e))); } };
  return { win, sent, listeners };
}
const says = (m, win, data) => ({ origin: DESK, source: win.parent, data: { source: 'cloud-desk', type: 'mail-files', id: m.id, ...data } });
{ // only the Desk's own answer to this very question counts
  const p = page((m, win) => [{ ...says(m, win, { ok: true, answer: 1 }), origin: 'https://evil.example' }, { ...says(m, win, { ok: true, answer: 2 }), source: {} },
    says({ id: 'other' }, win, { ok: true, answer: 3 }), says(m, win, { sent: 5, total: 10 }), says(m, win, { ok: true, answer: 4 })]);
  const steps = [];
  assert.equal(await lib.deskFor(p.win, DESK).call('limits', {}, { progress: (...a) => steps.push(a) }), 4);
  assert.deepEqual([steps, p.sent[0][1], p.listeners.size], [[[5, 10]], DESK, 0]);
}
{
  const no = page((m, win) => [says(m, win, { ok: false, code: 'virus', message: 'This file has a virus.' })]);
  await assert.rejects(lib.deskFor(no.win, DESK).call('upload'), (e) => e.code === 'virus' && e.message === 'This file has a virus.');
  await assert.rejects(lib.deskFor(page(() => []).win, DESK).call('limits', {}, { wait: 20 }), (e) => e.code === 'no_answer');
  const p = page(() => []), stop = new AbortController(), asked = lib.deskFor(p.win, DESK).call('upload', {}, { signal: stop.signal });
  stop.abort();
  await assert.rejects(asked, (e) => e.code === 'stopped');
  assert.equal(p.sent.at(-1)[0].call, 'stop');
}
'''


class Webmail(unittest.TestCase):
    def test_a_mail_with_files_is_sent_goes_on_and_is_never_sent_twice(self):
        node = shutil.which('node')
        version = subprocess.run([node, '--version'], capture_output=True, text=True).stdout if node else ''
        if not version or int(re.match(r'v(\d+)', version)[1]) < 24:
            self.skipTest('needs Node.js 24')
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(LIB, Path(folder) / 'lib.ts')
            script = Path(folder) / 'try.mjs'
            script.write_text(TRY.replace('from LIB', "from './lib.ts'"), encoding='utf-8')
            done = subprocess.run([node, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-3000:])

    def test_the_composer_and_the_client_are_joined(self):
        self.assertIn("await uploadAttachment(target, newFile, {", COMPOSER)
        self.assertNotIn('target.uploadBlob(newFile', COMPOSER)
        self.assertIn('putFilesInMails(); });', (MAIL / 'overlay/stores/auth-store.ts').read_text(encoding='utf-8'))
        self.assertIn('<CloudMailFiles />', (MAIL / 'overlay/app/(main)/layout.tsx').read_text(encoding='utf-8'))
        self.assertIn("throw new Error(`The mail client has changed", CLIENT)

    def test_the_overlay_names_every_file(self):
        added = json.loads((MAIL / 'upstream.json').read_text())['overlay_base']['added']
        for name in ('lib/cloud-mail-files.ts', 'lib/cloud-mail-client.ts', 'components/cloud-mail-files.tsx'):
            self.assertIn(name, added)


if __name__ == '__main__':
    unittest.main()
