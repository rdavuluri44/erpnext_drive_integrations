// "Report error" (src/report.js): what is covered, whose a kept report is, and that it is sent once and by its person only. Written with AI assistance (Claude).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { Reports, parse, cover, paint, newest } = require('../../src/report.js');
const { parseDeskCall } = require('../../src/core.js');

const RULE = path.join(__dirname, '../../../../../erpnext_drive_integrations/error_reports');
const WORDS = JSON.parse(fs.readFileSync(path.join(RULE, 'grey.json'), 'utf8')), grey = require(path.join(RULE, 'grey.js'))(WORDS);
const G = WORDS.grey, ONE = '1'.repeat(32), FIRST = { user: 'first@example.com', names: ['First Person'] }, SECOND = { user: 'second@example.com', names: [] };
const CALL = { id: ONE, kind: 'page_not_open', page: 'desk.not_opened', code: 'NO_ANSWER', message: 'The page did not open.', all: false, boxes: [], message_box: [0, 0, 50, 20], labels: [], names: [] };
const LOG = '2027-01-01 10:00:00 start: 1.0.0\r\n';

function make(t, more = {}) {
  const folder = more.folder || path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'wc-report-')), 'reports');
  if (!more.folder) t.after(() => fs.rmSync(path.dirname(folder), { recursive: true, force: true }));
  const it = { sent: [], told: [], lines: [], person: FIRST, at: Date.parse('2027-01-01T10:00:00Z'), answer: call => (call === 'open' ? { ok: true, case: 'W-1042', state: 'open' } : { ok: true }) };
  Object.assign(it, more);
  it.folder = folder;
  it.reports = new Reports({ folder, now: () => it.at, grey, version: '1.0.0', name: 'wc-1', who: async () => it.person, post: async (call, body) => { it.sent.push([call, body]); return it.answer(call, body); }, tell: e => it.told.push(e), log: l => it.lines.push(l) });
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

test('everything is covered unless every sign says otherwise', () => {
  const of = more => cover({ ...CALL, ...more }, 'Words.', grey, 100, 100);
  assert.deepEqual(of({ boxes: [[1, 2, 3, 4]] }), { all: false, boxes: [[1, 2, 3, 4]], words: [] });
  for (const more of [{ all: true }, { all: undefined }, { all: 0 }, { page: 'desk.mail' }, { page: 'a.new.page' }, { boxes: null }, { boxes: [[1, 2, 3]] }, { boxes: [[1, 2, 3.5, 4]] }, { boxes: [[1, 2, -3, 4]] }, { boxes: [[1, 2, NaN, 4]] }, { boxes: Array(33).fill([1, 2, 3, 4]) }])
    assert.equal(of(more).all, true, JSON.stringify(more));
});

test('only fixed words and the covered sentence are drawn again, inside the picture', () => {
  const words = more => cover({ ...CALL, all: true, ...more }, 'Words.', grey, 100, 100).words;
  assert.deepEqual(words({ labels: [{ text: 'Try again', box: [0, 0, 10, 10] }, { text: 'First Person', box: [0, 0, 10, 10] }, { text: 'Close', box: [95, 0, 10, 10] }, null] }), [{ text: 'Try again', box: [0, 0, 10, 10] }, { text: 'Words.', box: [0, 0, 50, 20] }]);
  assert.deepEqual(words({ labels: Array(33).fill({ text: 'Try again', box: [0, 0, 10, 10] }), message_box: [0, 0, 101, 5] }), []);
  assert.deepEqual(words({ message_box: null }), []);
});

test('the boxes are painted in the bytes, also over the edge, and a picture of another size is refused', () => {
  const bytes = Buffer.alloc(4 * 3 * 4, 7);
  assert.equal(paint(bytes, 4, 3, [[-1, -1, 2, 2], [3, 2, 9, 9], [50, 0, 5, 5]]), true);
  const grey4 = Buffer.from([0x9a, 0x9a, 0x9a, 0xff]);
  for (let y = 0; y < 3; y++) for (let x = 0; x < 4; x++) assert.equal(bytes.subarray((y * 4 + x) * 4, (y * 4 + x) * 4 + 4).equals(grey4), (x === 0 && y === 0) || (x === 3 && y === 2), `${x} ${y}`);
  assert.equal(paint(bytes, 3, 3, []), false);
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

test('five wait at most, for seven days, and one press is one report', async t => {
  const it = make(t, { person: null });
  for (let n = 1; n <= 6; n++) { it.at += 1000; it.reports.take({ ...CALL, id: String(n).repeat(32) }, FIRST, null, LOG); }
  it.reports.take({ ...CALL, id: '6'.repeat(32) }, FIRST, null, LOG);
  assert.deepEqual(files(it), [2, 3, 4, 5, 6].map(n => String(n).repeat(32) + '.json').concat('key'));
  it.at += 8 * 86400000;
  await it.reports.send();
  assert.deepEqual(files(it), ['key']);
});

test('of a long log the newest whole lines go', () => {
  assert.equal(newest('one\ntwo\nthree', 8), 'three');
  assert.equal(newest('one\ntwo', 100), 'one\ntwo');
});

test('a page inside the Desk that did not open: its origin and a code, nothing else', () => {
  const { frameFailure } = require('../../src/core.js');
  assert.deepEqual(frameFailure('https://mail.example.com/a/b?c=d#e', 502, 0), { origin: 'https://mail.example.com', code: 'SERVER_ERROR' });
  assert.deepEqual(frameFailure('https://mail.example.com/', 0, -118), { origin: 'https://mail.example.com', code: 'NO_ANSWER' });
  for (const [address, status, error] of [['https://mail.example.com/', 200, 0], ['https://mail.example.com/', 404, 0], ['https://mail.example.com/', 0, -3], ['https://mail.example.com/', 0, -20], ['https://mail.example.com/', 0, -22], ['about:blank', 0, -2], ['x', 500, 0]])
    assert.equal(frameFailure(address, status, error), null, `${address} ${status} ${error}`);
});
