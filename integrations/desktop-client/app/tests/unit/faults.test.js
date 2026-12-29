// Fault reports (src/faults.js): what sets one off, what is in it, what never is, and how it is sent. Written with AI assistance (Claude).
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), os = require('node:os'), path = require('node:path'), crypto = require('node:crypto');
const { KINDS, PARTS, Faults, Hangs, processes, stands, eventOf, eventsOf, CODES } = require('../../src/faults.js');
const win = require('../../src/win.js');
const EVENTS = JSON.parse(fs.readFileSync(path.join(__dirname, '../../../../../erpnext_drive_integrations/fault_logs/events.json'), 'utf8')).events;
const T0 = Date.parse('2026-12-28T15:00:00Z'), MIN = 60000;

function make(more = {}) {
  const data = more.data || fs.mkdtempSync(path.join(os.tmpdir(), 'wc-faults-')), clock = { t: more.t || T0, up: more.up || 5000000 }, sent = [], answers = more.answers || [];
  const f = new Faults({ data, version: '0.4.1', origin: 'https://erp.example.com', now: () => clock.t, up: () => clock.up, read: win.readWhole, write: win.writeWhole, memory: () => ({ total_mb: 8000, free_mb: 900 }), mode: () => 'work',
    sign: async sha => (more.sign ? more.sign(sha) : { machine_key: 'a'.repeat(32), signature: sha + sha }), post: (origin, body, done) => { sent.push(JSON.parse(body)); done(...(answers.shift() || [200, 'ok'])); }, ...more.over });
  const goes = async () => { f.send(); await new Promise(d => setTimeout(d, 20)); };
  const pass = ms => { clock.t += ms; clock.up += ms; };
  return { f, data, clock, sent, goes, pass, report: n => JSON.parse(sent[n].report) };
}

test('a page that hangs is told at once, from the main process, with what came before as codes', async () => {
  const { f, sent, goes, pass, report } = make();
  f.line('start: 0.4.1'); pass(11 * MIN); f.line('download: given to the Desk'); pass(30000); f.line('page: did not load, -105, desk'); f.slow('desk');
  await goes();
  assert.equal(sent.length, 1);
  const r = report(0);
  assert.deepEqual([r.kind, r.part, r.mode, r.version, r.at, r.now, r.again], ['page_hung', 'desk', 'work', '0.4.1', '2026-12-28T15:11:30Z', '2026-12-28T15:11:30Z', 0]);
  assert.deepEqual(r.log, [{ s: 30, e: 'file_downloaded' }, { s: 0, e: 'page_not_loaded', n: 105 }]);      // the start was longer ago
  assert.deepEqual(r.mem, { total_mb: 8000, free_mb: 900 });
  const digest = crypto.createHash('sha256').update(sent[0].report).digest('hex');
  assert.equal(sent[0].signature, digest + digest);
  assert.equal(f.waiting, 0);
});

test('each kind of what must never go, planted in every line of the log', async () => {
  const planted = ['password=Mango-Tree-77', 'eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIx', '9f86d081884c7d659a2feaa0c55ad015', '"please pay Ravi"', 'salary-december.xlsx', 'C:\\Users\\ravi\\x', '/home/ravi/letters', 'Notice to Meena',
    'https://bank.example.org/login?a=1', 'bank.example.org', 'ravi@example.com', '192.168.1.20', '+91 98480 22338', '\u0c30\u0c35\u0c3f'];
  const lines = ['page: ', 'page: did not load, ', 'site: blocked in a page, ', 'web: ', 'download: ', 'program: an error, ', 'node: lost ', 'update: looked, ', 'calls: ', 'start: ', ''];
  const { f, sent, goes, pass } = make();
  for (const p of planted) {
    for (const l of lines) f.line(l + p);
    f.happened('page_hung', 'desk'); await goes(); pass(61 * MIN);
  }
  assert.equal(sent.length, planted.length);
  for (const p of planted) for (const s of sent) assert.ok(!s.report.includes(p) && !s.report.includes(JSON.stringify(p).slice(1, -1)), p);
  const words = new Set([...Object.keys(EVENTS), 'v', 'id', 'client', 'windows', 'name', 'version', 'at', 'now', 'kind', 'part', 'mode', 'again', 'up_s', 'mem', 'total_mb', 'free_mb', 'log', 's', 'e', 'n', 'machine_key', 'page_hung', 'desk', 'work', '0.4.1']);
  JSON.parse(sent[0].report, (k, v) => { if (k && !/^\d+$/.test(k)) assert.ok(words.has(k), k); if (typeof v === 'string') assert.ok(words.has(v) || /^[0-9a-f]{32}$/.test(v) || /^2026-[\dT:-]+Z$/.test(v), v); return v; });
});

test('every line that the program writes has its code, and every code its words at the ERP', () => {
  for (const [, code] of CODES) assert.ok(EVENTS[code], code);
  for (const code of ['other']) assert.ok(EVENTS[code]);
  const say = { 'node: connected': 'private_network_back', 'node: lost timeout': 'private_network_lost', 'end': 'program_ended', 'page: paused': 'page_loaded', 'rights: a download was refused': 'file_refused', 'web: a page ended by itself': 'page_crashed', 'window: Esc twice': 'other', 'start: 1.2.3': 'program_started', [win.thisSystem('1.2.3', 'ab'.repeat(32))]: 'other' };
  for (const [line, code] of Object.entries(say)) assert.equal(eventOf(line).e, code, line);
  assert.deepEqual(eventOf('page: the sign-in failed, 403'), { e: 'sign_in_failed', n: 403 });
});

test('the same fault again is a count, another is a report of its own', async () => {
  const { f, sent, goes, pass, report } = make();
  for (let i = 0; i < 5; i++) { f.slow('desk'); pass(1000); }
  assert.equal(f.waiting, 1);
  await goes();
  assert.equal(report(0).again, 4);
  f.slow('desk'); f.slow('browser');      // told already: it goes with the next report
  assert.equal(f.waiting, 1);
  await goes(); pass(10 * MIN); f.slow('desk'); await goes();
  assert.deepEqual([sent.length, report(1).part, report(2).again], [3, 'browser', 1]);
});

test('six an hour, twenty kept, a week at most', async () => {
  const { f, sent, goes, pass, data } = make();
  const parts = Array.from({ length: 25 }, (_, i) => 'p' + i);
  for (const p of parts) f.happened('page_hung', p);
  assert.equal(f.waiting, 20);
  for (let i = 0; i < 9; i++) await goes();
  assert.equal(sent.length, 6);
  const later = make({ data, t: T0 + 30 * MIN });      // a new start does not begin the hour again
  await later.goes();
  assert.equal(later.sent.length, 0);
  pass(61 * MIN); await goes();
  assert.ok(sent.length > 6);
  pass(8 * 24 * 60 * MIN); await goes();
  assert.equal(f.waiting, 0);
});

test('the most serious goes first and is dropped last', async () => {
  const { f, goes, report } = make(), kinds = () => JSON.parse(fs.readFileSync(f.file, 'utf8')).queue.map(r => `${r.kind} ${r.part}`);
  f.happened('page_hung', 'browser'); f.happened('page_hung', 'desk'); f.happened('screen_frozen', 'screen');
  for (let i = 0; i < 25; i++) f.happened('page_crashed', 'p' + i);
  assert.equal(f.waiting, 20);
  assert.ok(kinds().includes('screen_frozen screen') && !kinds().includes('page_hung browser') && kinds().includes('page_crashed p24'));
  await goes(); await goes();
  assert.equal(report(0).kind, 'screen_frozen');
});

test('a report that is refused for now lets the next one pass', async () => {
  const { f, sent, goes, pass, report } = make({ answers: [[429, 'too_many'], [200, 'ok'], [200, 'ok']] });
  f.happened('start_failed', 'start'); f.happened('screen_frozen', 'screen');
  await goes(); await goes();
  assert.deepEqual([report(0).kind, report(1).kind, f.waiting], ['start_failed', 'screen_frozen', 1]);
  await goes();
  assert.equal(sent.length, 2);      // it waits its hour
  pass(61 * MIN); await goes();
  assert.deepEqual([report(2).kind, f.waiting], ['start_failed', 0]);
});

test('a website that hangs all day keeps no frozen screen away', async () => {
  const { f, sent, goes, pass } = make();
  for (let m = 0; m < 20 * 60; m += 11) {
    f.happened('page_hung', 'browser');
    if (m === 660) f.happened('screen_frozen', 'screen');
    await goes(); await goes();
    if (m === 660) assert.ok(sent.some(s => JSON.parse(s.report).kind === 'screen_frozen'), 'at once');
    pass(11 * MIN);
  }
  const of = part => sent.filter(s => JSON.parse(s.report).part === part).length;
  assert.deepEqual([of('browser'), of('screen')], [6, 1]);
});

test('the classes and allowances are the ERP\'s own', () => {
  const rules = fs.readFileSync(path.join(__dirname, '../../../../../erpnext_drive_integrations/fault_logs/rules.py'), 'utf8'), ours = fs.readFileSync(path.join(__dirname, '../../src/faults.js'), 'utf8');
  for (const m of /ALLOWED = \{(.*)\}/.exec(rules)[1].matchAll(/'(\w+)': \((\d+), (\d+)/g)) assert.ok(ours.includes(`${m[1]}: [${m[2]}, ${m[3]}]`), m[0]);
  const kinds = [.../^SERIOUS = \{(.*)\}/m.exec(rules)[1].matchAll(/'(\w+)'/g)].map(m => m[1]);
  assert.deepEqual([.../SERIOUS = new Set\(\[(.*?)\]/.exec(ours)[1].matchAll(/'(\w+)'/g)].map(m => m[1]).sort(), kinds.sort());
});

test('without a network it stays on the disk and goes after the next start', async () => {
  const one = make({ answers: [[0, '']] });
  one.f.slow('desk'); await one.goes();
  assert.equal(one.f.waiting, 1);
  const two = make({ data: one.data, t: T0 + 90 * MIN });
  await two.goes();
  assert.deepEqual([two.report(0).id, two.report(0).at, two.report(0).now], [JSON.parse(one.sent[0].report).id, '2026-12-28T15:00:00Z', '2026-12-28T16:30:00Z']);
  assert.equal(make({ data: one.data }).f.waiting, 0);
});

test('what each answer means', async () => {
  for (const [answer, stays] of [[[400, 'bad_request'], 0], [[400, 'too_big'], 0], [[400, 'too_old'], 0], [[404, 'off'], 0], [[404, ''], 1], [[403, 'not_known'], 1], [[403, ''], 1], [[429, 'too_many'], 1], [[503, 'not_available'], 1], [[502, ''], 1], [[302, ''], 1], [[200, ''], 1]]) {
    const { f, goes } = make({ answers: [answer] });
    f.slow('desk'); await goes();
    assert.equal(f.waiting, stays, String(answer));
    f.ends();
  }
});

test('a PC that is not approved sends nothing, and sends it once it is', async () => {
  let known = null;
  const { f, sent, goes } = make({ sign: sha => known && { ...known, signature: sha + sha } });
  f.happened('sign_in_failed', 'sign_in'); await goes();
  assert.equal(sent.length, 0);
  known = { machine_key: 'b'.repeat(32) };
  f.soon(); await goes();
  assert.equal(sent.length, 1);
});

test('without a node, or without settings, it does nothing', async () => {
  const { f, sent, goes } = make({ over: { origin: '' } });
  f.slow('desk'); await goes();
  assert.deepEqual([f.waiting, sent.length], [0, 0]);
});

test('a run that ended without a word is told at the next start, with its own last lines', () => {
  const d = new Date(T0), two = n => String(n).padStart(2, '0'), at = m => { const x = new Date(+d + m * MIN); return `${x.getFullYear()}-${two(x.getMonth() + 1)}-${two(x.getDate())} ${two(x.getHours())}:${two(x.getMinutes())}:${two(x.getSeconds())} `; };
  const log = `${at(0)}start: 0.4.0\r\n${at(20)}node: lost\r\n${at(22)}page: slow to answer\r\nhalf a line`;
  assert.deepEqual(eventsOf(log).map(x => x.e), ['private_network_lost', 'page_slow']);
  const first = make({ t: T0 });
  first.f.starts(''); first.f.isUp();
  clearInterval();
  const next = make({ data: first.data, t: T0 + 30 * MIN, up: 5000000 + 30 * MIN });
  next.f.starts(log);
  assert.equal(next.f.waiting, 1);
  const [r] = JSON.parse(fs.readFileSync(next.f.file, 'utf8')).queue;
  assert.deepEqual([r.kind, r.at, r.mem, r.log.map(x => x.s)], ['program_crashed', T0 + 22 * MIN, undefined, [120, 0]]);
  // It never came up: another kind. The PC was restarted in between, or the end was a good one: nothing.
  const third = make({ data: next.data, t: T0 + 31 * MIN, up: 5000000 + 31 * MIN });
  third.f.starts(''); assert.equal(JSON.parse(fs.readFileSync(third.f.file, 'utf8')).queue[1].kind, 'start_failed');
  const booted = make({ data: next.data, t: T0 + 60 * MIN, up: 20000 });
  booted.f.starts(''); assert.equal(booted.f.waiting, 2);
  booted.f.isUp(); booted.f.ends();
  assert.ok(!fs.existsSync(booted.f.mark));
  first.f.ends();
});

test('the program itself stood still: told when it goes on, not after a sleep or a box that waits', t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  const { f, pass } = make();
  f.isUp();
  const still = ms => { pass(ms); f.beat(); };
  still(5000); still(20000); t.mock.timers.tick(3000);
  assert.equal(f.waiting, 0);
  still(5000 + 8 * 60 * MIN); t.mock.timers.tick(3000);      // a night
  still(2 * MIN); f.woke(); t.mock.timers.tick(3000);        // a short sleep; Windows said so after it
  f.holds(() => pass(2 * MIN)); still(5000); t.mock.timers.tick(3000);
  assert.equal(f.waiting, 0);
  pass(2 * MIN); still(45000); t.mock.timers.tick(3000);
  assert.equal(f.waiting, 1);
  f.ends();
});

function hangs(pages) {
  const said = [], clock = { up: 1000000 }, state = { boxed: false, pages };
  const h = new Hangs({ ended: p => said.push('ended ' + p), pages: () => state.pages, boxed: () => state.boxed, hung: p => said.push('hung ' + p), back: () => said.push('back'), box: open => said.push(open ? 'box' : 'no box'), waits: p => said.push('waits ' + p) });
  const goes = async seconds => { for (let i = 0; i < seconds; i++) { clock.up += 1000; h.tick(clock.up); await null; await null; } };
  return { h, said, clock, state, goes };
}
const page = (key, part) => { const p = { key, part, asked: 0, answers: true, open: [], ended: () => false }; p.ask = () => { p.asked++; return p.answers ? Promise.resolve(0) : new Promise(done => p.open.push(done)); }; return p; };

test('the pages in front are asked every 5 seconds; one that is silent for 15 is told once', async () => {
  const desk = page('1 1', 'desk'), editor = page('1 2', 'editor'), { said, state, goes } = hangs([desk, editor]);
  await goes(60);
  assert.deepEqual([desk.asked, editor.asked, said], [12, 12, []]);
  editor.answers = false;
  await goes(14); assert.deepEqual(said, []);
  await goes(8); assert.deepEqual(said, ['hung editor']);
  const asked = editor.asked;
  await goes(300);
  assert.deepEqual(said, ['hung editor']);
  assert.ok(editor.asked - asked <= 5, 'its questions do not pile up');
  editor.answers = true; editor.open.forEach(done => done(0)); await goes(2);
  assert.deepEqual(said, ['hung editor', 'back']);
  desk.ask = () => Promise.reject(new Error('gone')); await goes(60);      // that document has gone: no hang
  state.pages = [editor]; const before = desk.asked; await goes(60);      // not in front any more
  assert.deepEqual([said.length, desk.asked], [2, before]);
});

test('after a sleep, and behind a box, a page is not told as hung', async () => {
  const desk = page('1 1', 'desk'), { h, said, clock, state, goes } = hangs([desk]);
  await goes(6); desk.answers = false; await goes(6);
  clock.up += 3600000; await goes(10);
  assert.deepEqual(said, []);
  state.boxed = true; await goes(290);
  h.clicked(clock.up);                                    // the box has just come: people read it
  assert.deepEqual(said, ['box']);
  await goes(20); h.clicked(clock.up); h.clicked(clock.up);
  assert.deepEqual(said, ['box', 'waits desk']);         // once for each box
  state.boxed = false; await goes(10); h.clicked(clock.up);
  assert.deepEqual(said, ['box', 'waits desk', 'no box']);
  await goes(20);
  assert.deepEqual(said.slice(3), ['hung desk']);        // the box has gone and it is still silent
});

test('the most telling frame names a process, and one that has just gone stops nothing', () => {
  const frame = (processId, url, more) => ({ processId, osProcessId: processId * 10, url, origin: new URL(url).origin, visibilityState: 'visible', ...more });
  const gone = { get processId() { throw new Error('disposed'); } }, chat = 'https://chat.example.com', ask = { part: 'desk', chat, alive: () => true };
  const desk = frame(1, 'https://desk.example.com/app'), drive = frame(2, 'https://drive.example.com/files'), wrap = frame(2, 'https://office.example.com/hosting/wopi/word'), editor = frame(2, 'https://office.example.com/web-apps/apps/documenteditor/main/');
  const parts = (frames, more) => processes(frames, { ...ask, ...more }).map(p => `${p.id} ${p.part}${p.main ? ' main' : ''}`);
  assert.deepEqual(parts([desk, drive, wrap, editor, frame(3, chat + '/room')]), ['1 desk main', '2 editor', '3 chat']);
  assert.deepEqual(parts([desk, gone, drive, gone, editor]), ['1 desk main', '2 editor']);
  assert.deepEqual(parts([desk, { ...editor, visibilityState: 'hidden' }]), ['1 desk main']);
  assert.deepEqual(parts([desk, editor], { alive: pid => pid !== 20 }), ['1 desk main']);
  assert.deepEqual(parts([desk, editor], { part: 'browser' }), ['1 browser main', '2 browser']);      // a website cannot name itself the editor
  const dead = pid => pid !== 20, crashed = { get osProcessId() { throw new Error('disposed'); } };
  assert.equal(stands([desk, gone, editor], [drive, editor], dead), true);
  assert.equal(stands([desk, crashed], [crashed], dead), true);                     // what Electron does (GitHub, 28 December 2026)
  assert.equal(stands([desk, gone], [editor], dead), false);                        // another one has just gone
  assert.equal(stands([desk, editor], [editor], () => true), false);                // the same frame with a process that runs: it went elsewhere
  assert.equal(stands([desk], [editor], dead), false);                              // it was closed
});

test('a frame whose process ended is told once', async () => {
  const desk = page('1 1', 'desk'), editor = page('1 2', 'editor'), { said, state, goes } = hangs([desk, editor]);
  await goes(6); editor.ended = () => true; await goes(6);
  state.pages = [desk]; await goes(60);
  assert.deepEqual(said, ['ended editor']);
  desk.ask = () => { throw new Error('at once'); };
  await goes(30);
  assert.deepEqual(said, ['ended editor']);
});

test('a process that has ended is known as such', async () => {
  const child = require('node:child_process').spawn(process.execPath, ['-e', 'setInterval(() => {}, 1000)']);
  assert.deepEqual([win.alive(process.pid), win.alive(child.pid), win.alive(0), win.alive(undefined)], [true, true, false, false]);
  await new Promise(done => { child.on('exit', done); child.kill(); });
  assert.equal(win.alive(child.pid), false);
});

test('a box behind which every page answers is no fault', async () => {
  const { h, said, clock, state, goes } = hangs([page('1 1', 'desk')]);
  state.boxed = true; await goes(400); h.clicked(clock.up);
  assert.deepEqual(said, ['box']);
});

test('the engine\'s own words', () => {
  const { f } = make(), kinds = () => JSON.parse(fs.readFileSync(f.file, 'utf8')).queue.map(r => `${r.kind} ${r.part}`);
  f.gone('desk', 'clean-exit'); f.gone('', 'crashed'); f.helper('Utility', 'clean-exit');
  assert.equal(f.waiting, 0);
  f.gone('browser', 'crashed'); f.gone('desk', 'oom'); f.helper('GPU', 'crashed'); f.helper('Utility', 'killed');
  assert.deepEqual(kinds(), ['page_crashed browser', 'out_of_memory desk', 'graphics_crashed graphics', 'helper_crashed program']);
});

test('the network drops again and again; an update that did not come up is told once', () => {
  const { f, pass, data } = make(), status = v => JSON.stringify({ reason: 'version_failed', offered: v });
  for (let i = 0; i < 4; i++) { f.dropped(); pass(8 * MIN); }
  assert.equal(f.waiting, 0);
  f.dropped(); f.dropped();
  assert.equal(f.waiting, 1);
  f.updater(status('0.5.0')); f.updater(status('0.5.0')); f.updater('{'); f.updater('null'); f.updater(status('x y')); f.updater('{"reason":"network","offered":"0.6.0"}');
  assert.equal(f.waiting, 2);
  const again = make({ data });
  again.f.updater(status('0.5.0'));
  assert.equal(again.f.waiting, 2);
});

test('an update that did not work is told once for its version, by whichever way it is seen and after a restart too', () => {
  const { f, data } = make();
  f.update('0.5.0'); f.update('0.5.0');
  const next = make({ data, t: T0 + 60 * MIN });
  next.f.update('0.5.0'); next.f.updater('{"reason":"version_failed","offered":"0.5.0"}');
  assert.equal(next.f.waiting, 1);
  next.f.update('0.6.0'); next.f.update('');
  assert.equal(next.f.waiting, 2, 'the same kind within ten minutes is a count');
});

test('a page behind an open box is no hang', () => {
  let open = true;
  const { f } = make({ over: { boxed: () => open } });
  f.slow('desk'); assert.equal(f.waiting, 0);
  open = false;
  f.slow('desk'); assert.equal(f.waiting, 1);
});

test('what comes back from the disk is made again of the known fields', async () => {
  const id = 'c'.repeat(32), good = { v: 1, id, client: 'windows', name: 'windows', version: '0.4.0', at: T0, kind: 'page_hung', part: 'desk', mode: 'work', again: 2, up_s: 9, log: [{ s: 3, e: 'page_slow', n: 4 }], mem: { total_mb: 8, free_mb: 1 } };
  const back = queue => { const data = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-faults-')); fs.writeFileSync(path.join(data, 'faults.json'), JSON.stringify({ queue, sent: {}, offer: 7 })); return make({ data }); };
  for (const bad of [null, 1, 'x', [], { ...good, id: 7 }, { ...good, id: [id] }, { ...good, at: 'now' }, { ...good, at: 1e300 }, { ...good, kind: 'Ravi' }, { ...good, part: 'letter' }, { ...good, version: 'x y' }, { ...good, version: {} }]) assert.equal(back([bad]).f.waiting, 0, JSON.stringify(bad));
  const planted = back([{ ...good, name: 'PC of Ravi', title: 'letter', mode: 'letter', again: 'x', log: [{ s: 3, e: 'page_slow', n: 4, text: 'letter' }, { s: 1, e: 'letter' }, null, 5], mem: { total_mb: 8, free_mb: 1, who: 'Ravi' } }]);
  await planted.goes();
  const { machine_key, now, ...sent } = planted.report(0);
  assert.deepEqual(sent, { ...good, at: '2026-12-28T15:00:00Z', mode: 'none', again: 0 });
  for (const log of [undefined, 7, {}]) { const it = back([{ ...good, log }]); await it.goes(); assert.deepEqual(it.report(0).log, []); }
  const rules = fs.readFileSync(path.join(__dirname, '../../../../../erpnext_drive_integrations/fault_logs/rules.py'), 'utf8');
  for (const [name, ours] of [['KINDS', KINDS], ['PARTS', PARTS]]) assert.deepEqual([...new RegExp(`^${name} = \\(([^)]*)\\)`, 'm').exec(rules)[1].matchAll(/'(\w+)'/g)].map(m => m[1]).sort(), [...ours].sort(), name);
});

test('a clock that is set right keeps the reports and their distance in time', async () => {
  for (const by of [400 * 24 * 60 * MIN, -400 * 24 * 60 * MIN]) {
    const { f, clock, sent, goes, pass, report } = make({ answers: [[0, '']] });
    f.line('node: lost'); pass(1 * MIN); f.slow('desk'); await goes();
    pass(2 * MIN); clock.t += by;      // the clock only, not the time since Windows started
    f.line('node: connected'); f.slow('desk');
    assert.equal(f.waiting, 1, 'still the same fault');
    await goes();
    assert.deepEqual([f.waiting, Date.parse(report(1).now) - Date.parse(report(1).at), report(1).again, report(1).log], [0, 2 * MIN, 1, [{ s: 60, e: 'private_network_lost' }, { s: 0, e: 'other' }].slice(0, report(1).log.length)]);
    assert.equal(sent.length, 2);
  }
});

test('one fault that repeats fast is written once a minute, and at the end', t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] });
  let writes = 0;
  const { f } = make({ over: { write: () => { writes++; return true; } } });
  f.slow('desk');
  const first = writes;
  for (let i = 0; i < 500; i++) f.slow('desk');
  assert.equal(writes, first);
  t.mock.timers.tick(MIN); assert.equal(writes, first + 1);
  f.slow('desk'); f.ends();
  assert.equal(writes, first + 2);
});

test('a damaged file, a full disk and a server that is not there stop nothing', async () => {
  const data = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-faults-'));
  for (const bad of ['{', 'null', '[]', '{"queue":[1,{"id":"x"}],"sent":["a",["x",1],["serious"]]}']) { fs.writeFileSync(path.join(data, 'faults.json'), bad); assert.equal(make({ data }).f.waiting, 0); }
  const { f, sent, goes } = make({ over: { write: () => false } });
  f.slow('desk'); await goes();
  assert.equal(sent.length, 1);
  const real = make({ over: { post: undefined } });
  delete real.f.post;
  const { post } = new Faults({ data, version: '1', origin: '', now: Date.now, up: win.up, read: () => null, write: () => true });
  assert.deepEqual(await new Promise(d => post('https://127.0.0.1:9', '{}', (...x) => d(x))), [0, '']);
  assert.deepEqual(await new Promise(d => post('not an address', '{}', (...x) => d(x))), [0, '']);
});

test('the largest report the program can make stays below the limit', async () => {
  const { f, sent, goes } = make();
  for (let i = 0; i < 300; i++) f.line('page: did not load, -999999');
  f.slow('desk'); await goes();
  assert.ok(sent[0].report.length < 32 * 1024);
  assert.equal(JSON.parse(sent[0].report).log.length, 200);
});
