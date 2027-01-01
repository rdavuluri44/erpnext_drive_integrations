// "Report error" (src/report.js): what is covered, whose a kept report is, and that it is sent once and by its person only. Written with AI assistance (Claude).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { Reports, parse, words, newest } = require('../../src/report.js');
const { parseDeskCall } = require('../../src/core.js');

const RULE = path.join(__dirname, '../../../../../erpnext_drive_integrations/error_reports');
const WORDS = JSON.parse(fs.readFileSync(path.join(RULE, 'grey.json'), 'utf8')), grey = require(path.join(RULE, 'grey.js'))(WORDS);
const G = WORDS.grey, ONE = '1'.repeat(32), FIRST = { user: 'first@example.com', names: ['First Person'] }, SECOND = { user: 'second@example.com', names: [] };
const CALL = { id: ONE, kind: 'page_not_open', page: 'desk.not_opened', code: 'NO_ANSWER', message: 'The page did not open.', all: false, boxes: [], message_box: [0, 0, 50, 20], labels: [], names: [] };
const LOG = '2027-01-01 10:00:00 start: 1.0.0\r\n';

function make(t, more = {}) {
  const folder = more.folder || path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'wc-report-')), 'reports');
  if (!more.folder) t.after(() => fs.rmSync(path.dirname(folder), { recursive: true, force: true }));
  const it = { sent: [], told: [], lines: [], there: true, person: FIRST, at: Date.parse('2027-01-01T10:00:00Z'), answer: call => (call === 'open' ? { ok: true, case: 'W-1042', state: 'open' } : { ok: true }) };
  Object.assign(it, more);
  it.folder = folder;
  it.reports = new Reports({ folder, now: () => it.at, grey, version: '1.0.0', name: 'wc-1', who: async () => it.person, post: async (call, body) => { it.sent.push([call, body]); return it.answer(call, body); }, tell: e => it.there && it.told.push(e), log: l => it.lines.push(l) });
  it.soon = it.reports.soon.bind(it.reports);
  it.reports.soon = () => {};      // the tests send by themselves
  t.after(() => it.reports.ends());
  return it;
}
const files = it => fs.readdirSync(it.folder).sort();

test('the Desk always gets an answer, and only what has its form is taken', () => {
  assert.deepEqual(parse(CALL), CALL);
  assert.equal(parseDeskCall('report', [1, CALL]).report.id, ONE);
  assert.equal(parseDeskCall('report', [1, null]).report, null);
  assert.equal(parseDeskCall('report', [0, CALL]), null);
  for (const bad of [{ id: 'x' }, { id: [ONE] }, { kind: 'slow' }, { page: 'Mail' }, { page: '/desk/x y' }, { code: 'no' }, { code: 7 }, { message: 7 }, { message: 'x'.repeat(2001) }]) assert.equal(parse({ ...CALL, ...bad }), null, JSON.stringify(bad));
  assert.equal(parse([]), null);
  assert.deepEqual(parse({ ...CALL, names: ['a', 7, 'x'.repeat(81)] }).names, ['a']);
});

test('no picture of a page is ever taken, whatever the Desk says', () => {
  const app = fs.readFileSync(path.join(__dirname, '../../src/app.js'), 'utf8'), at = app.indexOf('  async reportPicture('), part = app.slice(at, app.indexOf('\n  }\n', at));
  assert.ok(at > 0 && part.includes('drawGrey'));
  assert.ok(!/capturePage|desktopCapturer|\.all\b|\.boxes\b|\.page\b/.test(part), 'a picture of the page, or a word of the Desk that could uncover one');
  const of = more => words({ ...CALL, labels: [{ text: 'Try again', box: [0, 0, 10, 10] }], ...more }, 'Words.', grey, 100, 100);
  for (const more of [{ page: 'windows.start', all: false, boxes: [] }, { all: false, boxes: [[1, 2, 3, 4]] }, { all: true }, { page: 'desk.mail' }]) assert.deepEqual(of(more), of({}), JSON.stringify(more));
});

test('only fixed words and the covered sentence are drawn again, inside the picture', () => {
  const drawn = more => words({ ...CALL, ...more }, 'Words.', grey, 100, 100);
  assert.deepEqual(drawn({ labels: [{ text: 'Try again', box: [0, 0, 10, 10] }, { text: 'First Person', box: [0, 0, 10, 10] }, { text: 'Close', box: [95, 0, 10, 10] }, null] }), [{ text: 'Try again', box: [0, 0, 10, 10] }, { text: 'Words.', box: [0, 0, 50, 20] }]);
  assert.deepEqual(drawn({ labels: Array(33).fill({ text: 'Try again', box: [0, 0, 10, 10] }), message_box: [0, 0, 101, 5] }), []);
  assert.deepEqual(drawn({ message_box: null }), []);
});

test('a report goes with its picture and its log, and then nothing of it stays', async t => {
  const it = make(t);
  it.reports.take({ ...CALL, message: 'First Person has no place.\nSecond too.', names: ['Second'] }, FIRST, Buffer.from('picture'), LOG + '2027-01-01 10:00:01 for first person and "x"\r\n');
  assert.equal(it.reports.unsent(FIRST.user), 1);
  it.at += 90000;
  await it.reports.send();
  assert.deepEqual(it.sent.map(([call, b]) => [call, b.part]), [['open', undefined], ['attach', 'picture'], ['attach', 'log']]);
  const report = JSON.parse(it.sent[0][1].report);
  assert.deepEqual(report, { v: 1, id: ONE, client: 'windows', name: 'wc-1', version: '1.0.0', kind: 'page_not_open', page: 'desk.not_opened', code: 'NO_ANSWER', message: `${G} has no place. ${G} too.`, ago_s: 90 });
  assert.match(Buffer.from(it.sent[2][1].data, 'base64').toString(), new RegExp(`for ${G} and ${G}`));
  assert.deepEqual([files(it), it.told, it.reports.unsent(FIRST.user)], [['key'], [{ id: ONE, state: 'sent', case: 'W-1042' }], 0]);
});

test('a kept report names nobody and goes only in its own person\'s session', async t => {
  const it = make(t, { person: null });
  it.reports.take(CALL, FIRST, null, LOG);
  const kept = files(it).map(f => fs.readFileSync(path.join(it.folder, f), 'utf8')).join('\n');
  assert.ok(!/first|person/i.test(kept.replace(/"names"/g, '')));
  const plain = require('node:crypto').createHash('sha256').update(FIRST.user).digest('hex');
  assert.ok(!kept.includes(plain), 'a plain hash of a name can be guessed');
  await it.reports.send();
  const again = make(t, { folder: it.folder, person: SECOND });      // the program started again, somebody else is in
  await again.reports.send();
  assert.deepEqual([it.sent, again.sent, again.reports.unsent(SECOND.user), again.reports.unsent('FIRST@example.com')], [[], [], 0, 1]);
  again.person = FIRST;
  await again.reports.send();
  assert.equal(again.sent[0][0], 'open');
  // two PCs never give one person the same mark
  const other = make(t, { person: null });
  other.reports.take(CALL, FIRST, null, LOG);
  assert.notEqual(JSON.parse(fs.readFileSync(path.join(other.folder, ONE + '.json'))).whose, JSON.parse(kept.split('\n')[0]).whose);
});

test('without the key what was kept is deleted', t => {
  const it = make(t, { person: null });
  it.reports.take(CALL, FIRST, null, LOG);
  fs.rmSync(path.join(it.folder, 'key'));
  const again = make(t, { folder: it.folder });
  assert.deepEqual([files(again), again.reports.unsent(FIRST.user)], [[], 0]);
});

test('no answer, a refusal for now and one for good', async t => {
  const it = make(t);
  it.reports.take(CALL, FIRST, null, LOG);
  for (const said of [null, {}, { ok: false, code: 'not_known' }, { ok: false, code: 'off' }, { ok: false, code: 'not_available' }, { ok: false, code: 'too_many', wait_s: 60 }, { ok: true }]) {
    it.answer = () => said;
    await it.reports.send();
    assert.equal(it.reports.unsent(FIRST.user), 1, JSON.stringify(said));
    it.at += 61000;
  }
  it.answer = () => { throw new Error('no connection'); };
  await it.reports.send();
  assert.ok(it.told.every(e => e.state === 'waiting'), 'never "sent" before the ERP said so');
  it.answer = () => ({ ok: false, code: 'id_taken' });
  await it.reports.send();
  assert.deepEqual([files(it), it.told.at(-1).state], [['key'], 'failed']);
});

test('a part that is refused does not undo the case, one without an answer comes again alone', async t => {
  const it = make(t);
  it.reports.take(CALL, FIRST, Buffer.from('p'), LOG);
  it.answer = (call, b) => (call === 'open' ? { ok: true, case: 'W-1' } : b.part === 'picture' ? { ok: false, code: 'too_big' } : null);
  await it.reports.send();
  assert.equal(it.reports.unsent(FIRST.user), 0, 'the ERP has the case');
  it.sent.length = 0;
  it.answer = () => ({ ok: true });
  await it.reports.send();
  assert.deepEqual([it.sent.map(([c, b]) => c + ' ' + b.part), files(it)], [['attach log'], ['key']]);
});

test('one that is stuck holds up no newer one: every case first, then the parts', async t => {
  const it = make(t), TWO = '2'.repeat(32);
  it.reports.take(CALL, FIRST, Buffer.from('p'), LOG);
  it.reports.take({ ...CALL, id: TWO }, FIRST, Buffer.from('p'), LOG);
  it.answer = (call, b) => (call === 'open' ? (b.report.includes(ONE) ? null : { ok: true, case: 'W-2' }) : { ok: true });
  await it.reports.send();
  assert.deepEqual([it.sent.map(([c, b]) => c + ' ' + (b.part || '')), it.reports.unsent(FIRST.user), files(it)], [['open ', 'open ', 'attach picture', 'attach log'], 1, [ONE + '.json', 'key']]);
  it.reports.take({ ...CALL, id: TWO }, FIRST, Buffer.from('p'), LOG);
  it.sent.length = 0;
  it.answer = (call, b) => (call === 'open' ? { ok: true, case: 'W-3' } : b.id === ONE ? null : { ok: true });
  await it.reports.send();
  assert.deepEqual(it.sent.map(([c, b]) => c + ' ' + (b.id || '').slice(0, 1)), ['open ', 'open ', 'attach 1', 'attach 2', 'attach 2']);
});

test('a time to wait that the ERP named is kept', async t => {
  const it = make(t);
  it.reports.take(CALL, FIRST, null, LOG);
  it.answer = () => ({ ok: false, code: 'too_many', wait_s: 60 });
  await it.reports.send();
  await it.reports.send();
  assert.equal(it.sent.length, 1);
  it.at += 61000;
  await it.reports.send();
  assert.equal(it.sent.length, 2);
});

test('five of one person wait at most: a sixth is refused, and nobody loses one', async t => {
  const it = make(t, { person: null }), many = n => String(n).repeat(32), names = all => all.map(n => many(n) + '.json').concat('key').sort();
  it.reports.take({ ...CALL, id: 'a'.repeat(32) }, SECOND, null, LOG);
  for (let n = 1; n <= 6; n++) { it.at += 1000; it.reports.take({ ...CALL, id: many(n) }, FIRST, null, LOG); }
  it.reports.take({ ...CALL, id: many(5) }, FIRST, null, LOG);      // one press is one report
  assert.deepEqual([files(it), it.told], [names([1, 2, 3, 4, 5, 'a']), [{ id: many(6), state: 'failed', case: '' }]]);
  assert.deepEqual([it.reports.unsent(FIRST.user), it.reports.unsent(SECOND.user)], [5, 1]);
  it.at += 8 * 86400000;
  await it.reports.send();
  assert.deepEqual(files(it), ['key'], 'seven days');
});

test('the person hears that one was too old', async t => {
  const it = make(t);
  it.reports.take(CALL, FIRST, null, LOG);
  it.at += 8 * 86400000;
  await it.reports.send();
  assert.deepEqual([it.sent, it.told, files(it)], [[], [{ id: ONE, state: 'failed', case: '' }], ['key']]);
});

test('after the Desk or the program is loaded again the person hears of each report, and nobody else does', async t => {
  const it = make(t);
  it.reports.take(CALL, FIRST, null, LOG);
  const again = make(t, { folder: it.folder, person: SECOND });      // the program started again
  await again.reports.back();
  assert.deepEqual(again.told, [], "not another person's");
  again.person = FIRST;
  await again.reports.back();
  assert.deepEqual(again.told, [{ id: ONE, state: 'waiting', case: '' }]);
  // it goes while the Desk loads: nobody hears it then, also not after another start
  again.there = false;
  await again.reports.send();
  assert.deepEqual([again.reports.unsent(FIRST.user), files(again)], [0, [ONE + '.json', 'key']]);
  const third = make(t, { folder: it.folder });
  await third.reports.back();
  await third.reports.back();
  await third.reports.send();
  assert.deepEqual([third.told, third.sent, files(third)], [[{ id: ONE, state: 'sent', case: 'W-1042' }], [], ['key']]);
});

test('somebody else signs in while the ERP answers: the next person hears nothing, the first one later', async t => {
  for (const answer of [{ ok: true, case: 'W-1042' }, { ok: false, code: 'bad_request' }, null]) {
    const it = make(t);
    it.reports.take(CALL, FIRST, null, '');
    it.answer = () => { it.person = SECOND; return answer; };
    await it.reports.send();
    await it.reports.back();
    await it.reports.send();
    assert.deepEqual([it.told, it.sent.length], [[], 1], JSON.stringify(answer));
    it.person = FIRST;
    await it.reports.back();
    assert.deepEqual(it.told.map(e => e.state), [answer ? answer.ok ? 'sent' : 'failed' : 'waiting']);
  }
});

test('that the ERP will never take one is kept too, until somebody was there to hear it', async t => {
  const it = make(t, { there: false });
  it.answer = () => ({ ok: false, code: 'bad_request' });
  it.reports.take(CALL, FIRST, Buffer.from('p'), LOG);
  await it.reports.send();
  assert.ok(!fs.readFileSync(path.join(it.folder, ONE + '.json'), 'utf8').includes(Buffer.from('p').toString('base64')), 'only that it failed');
  it.there = true;
  await it.reports.send();
  assert.deepEqual([it.told, it.sent.length, files(it)], [[{ id: ONE, state: 'failed', case: '' }], 1, ['key']]);
});

test('of a long log the newest whole lines go', () => {
  assert.equal(newest('one\ntwo\nthree', 8), 'three');
  assert.equal(newest('one\ntwo', 100), 'one\ntwo');
});

test('a page inside the Desk that did not open: its origin, a code and the name the Desk gave the frame', () => {
  const { frameFailure } = require('../../src/core.js'), M = 'https://mail.example.com';
  assert.deepEqual(frameFailure(M + '/a/b?c=d#e', 502, 0, 'place-holder-mail'), { origin: M, code: 'SERVER_ERROR', frame: 'place-holder-mail' });
  assert.deepEqual(frameFailure(M + '/', 0, -118, 'place-holder-drive-file-4_x'), { origin: M, code: 'NO_ANSWER', frame: 'place-holder-drive-file-4_x' });
  for (const name of [undefined, '', 'mail', 'place-holder-', 'place-holder-a b', 'place-holder-' + 'x'.repeat(101), 7]) assert.equal(frameFailure(M, 502, 0, name).frame, '', String(name));
  for (const [address, status, error] of [[M, 200, 0], [M, 404, 0], [M, 0, -3], [M, 0, -20], [M, 0, -22], ['about:blank', 0, -2], ['x', 500, 0]])
    assert.equal(frameFailure(address, status, error, 'place-holder-mail'), null, `${address} ${status} ${error}`);
});
