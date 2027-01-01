'use strict';
// Signing in with two characters from the phone (P422): src/phone.js, the hold on the sign-in page's own question, the lines and words that are let in.
// The sign-in service and the node are stand-ins; no window. Written with AI assistance (Claude).
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const { Phone, browserOf, signedIn, KEPT, FRESH } = require('../../src/phone.js'), core = require('../../src/core.js');
const SITE = 'https://sso.example.com', F = '0123456789abcdef0123456789abcdef', N = '0102030405060708', NOTE = 'the.note', ID = 'aabbccddeeff0011';
const step = (more = {}) => JSON.stringify({ component: 'ak-stage-prompt', fields: [{ field_key: 'browser', initial_value: F }, { field_key: 'note' }, { field_key: 'number' }], ...more });
const turn = async () => { for (let i = 0; i < 12; i++) await new Promise(done => setImmediate(done)); };

function make(t, more = {}) {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const it = { sent: [], log: [], passed: 0, reloads: 0, drawn: 0, done: 0, near: true, there: true, open: 0, at: 1000, asked: [], cookies: [], removed: [], whos: [], before: () => [403, '{}'], me: () => [403, '{}'], get: () => [200, step()], post: () => [200, '{"component":"xak-flow-redirect","to":"/"}'] };
  const fetch = async (url, o) => { const who = url.endsWith('/users/me/'); (who ? it.whos : it.asked).push({ url, ...o }); const [status, text] = (who ? (it.whos.length === 1 ? it.before : it.me) : o.method === 'GET' ? it.get : it.post)(); return { status, text: async () => text }; };
  it.phone = new Phone({ config: { hasNode: true, sign_in_site: SITE, deskOrigin: 'https://desk.example.com', ...more }, now: () => it.at, log: x => it.log.push(x), session: () => ({ fetch, cookies: { get: async () => it.cookies, remove: async (url, name) => { it.removed.push([url, name]); } } }),
    send: m => it.sent.push(m), refresh: () => { it.drawn++; it.phone.look(); }, pass: () => it.passed++, reload: () => it.reloads++, done: () => it.done++, near: () => it.near, there: () => it.there, passkeys: () => it.open });
  it.way = (on, known = true) => it.phone.said({ t: 'phone_way', on, known });
  it.passes = ms => { it.at += ms; t.mock.timers.tick(ms); };
  it.field = () => { it.phone.said({ t: 'phone_hears' }); it.phone.said({ t: 'phone_window', id: ID, seconds: 15 }); };
  it.ready = () => { it.way(true); assert.equal(it.phone.holds(), true); it.phone.asked(); it.field(); };
  it.types = async text => { const p = it.phone.typed(text); await p; await turn(); };
  return it;
}

test('the way is off: nothing is held, nothing shows, no request and no listening', t => {
  const it = make(t);
  it.phone.look();
  it.way(false);
  assert.equal(it.phone.holds(), false);
  it.field();
  assert.deepEqual([it.phone.shows, it.phone.types, it.asked.length, it.sent], [false, false, 0, [{ t: 'phone', at: 'page' }]]);
});

test('no node, no sign-in site of its own: as if this did not exist', t => {
  for (const more of [{ hasNode: false }, { sign_in_site: '' }, { sign_in_site: 'https://desk.example.com' }]) {
    const it = make(t, more);
    it.way(true);
    it.phone.look();
    assert.deepEqual([it.phone.able, it.phone.holds(), it.sent.length], [false, false, 0]);
    t.mock.timers.reset();
  }
});

test('nobody has said yet: the question waits, 3 seconds at most', t => {
  const it = make(t);
  assert.equal(it.phone.holds(), true);
  it.phone.asked();
  it.passes(2900);
  assert.deepEqual([it.passed, it.phone.shows], [0, false]);
  it.passes(200);
  assert.deepEqual([it.passed, it.phone.shows], [1, false]);
  it.way(true);      // too late for this page
  assert.equal(it.phone.shows, false);
});

test('the word comes in time: on shows the line, off or no answer lets the question go at once', t => {
  for (const [on, known, shows, passed] of [[true, true, true, 0], [false, true, false, 1], [false, false, false, 1]]) {
    const it = make(t);
    it.phone.holds(); it.phone.asked();
    it.way(on, known);
    assert.deepEqual([it.phone.shows, it.passed], [shows, passed]);
    t.mock.timers.reset();
  }
});

test('the last word counts a quarter of an hour; a page that stands changes only when it opens anew', t => {
  const it = make(t);
  it.way(true); it.phone.holds(); it.phone.asked();
  it.way(false);
  assert.equal(it.phone.shows, true);
  it.phone.moved();
  assert.equal(it.phone.holds(), false);
  it.at += KEPT;
  assert.equal(it.phone.holds(), true, 'too old: it waits for a new one');
});

test('the line only while this PC can hear a phone; "Show QR" always', t => {
  const it = make(t);
  it.way(true); it.phone.holds(); it.phone.asked();
  assert.deepEqual(it.phone.state, { code: 'rest', hears: false, quiet: false });
  it.phone.said({ t: 'phone_deaf', why: 'no_radio' }); it.phone.said({ t: 'phone_deaf', why: 'no_radio' });
  assert.deepEqual([it.phone.state.hears, it.log], [false, ['phone: not listening, no_radio']]);
  it.phone.said({ t: 'phone_hears' });
  assert.equal(it.phone.state.hears, true);
  it.phone.said({ t: 'phone_deaf', why: 'switched_off' });
  assert.equal(it.phone.state.hears, false);
  it.phone.qr();
  assert.equal(it.passed, 1);
});

test('the line can be pressed only while this PC is quiet', t => {
  const it = make(t), presses = () => it.sent.filter(m => m.t === 'phone_press').length;
  it.way(true); it.phone.holds(); it.phone.asked(); it.phone.said({ t: 'phone_hears' });
  it.phone.press();
  assert.deepEqual([presses(), it.phone.state.quiet], [0, false]);
  it.phone.said({ t: 'phone_quiet', on: true });
  assert.equal(it.phone.state.quiet, true);
  const shown = it.phone.state.code;
  it.phone.press();
  assert.deepEqual([presses(), it.phone.state.code, it.passed, it.reloads], [1, shown, 0, 0], 'and nothing else');
  it.phone.said({ t: 'phone_quiet', on: false });
  it.phone.press();
  assert.equal(presses(), 1);
  it.phone.said({ t: 'phone_quiet', on: true }); it.phone.lost();
  assert.equal(it.phone.state.quiet, false);
});

test('"Show QR" is today\'s question; after it was used, or after an hour, the page is loaded again and it goes through at once', t => {
  const it = make(t);
  it.ready();
  it.phone.qr();
  assert.deepEqual([it.passed, it.reloads, it.phone.shows, it.sent.at(-1)], [1, 0, false, { t: 'phone', at: 'page' }]);
  it.phone.passkeyEnded();      // closed without a sign-in
  it.passes(3000);
  assert.equal(it.phone.shows, true, 'the line is back');
  it.phone.qr();
  assert.deepEqual([it.passed, it.reloads], [1, 1]);
  it.phone.moved();
  assert.equal(it.phone.holds(), false, 'the page loaded again asks at once');
  it.phone.moved();
  assert.equal(it.phone.holds(), true, 'only that one');
  it.phone.asked();
  it.at += 3600000; it.way(true);
  it.phone.qr();
  assert.deepEqual([it.passed, it.reloads], [1, 2]);
  assert.ok(FRESH < 3600000);
});

test('the passkey window closed because the sign-in went on, or the page asks again: ours stays away', t => {
  const it = make(t);
  it.ready(); it.phone.qr();
  it.phone.passkeyEnded(); it.phone.moved(); it.passes(5000);
  assert.equal(it.phone.shows, false);
  it.phone.holds(); it.phone.asked(); it.phone.qr();
  it.phone.passkeyEnded(); it.open = 1; it.passes(5000);
  assert.equal(it.phone.shows, false);
});

test('two characters sign this browser in: F only after the typing, N and the note only in the body', async t => {
  const it = make(t);
  it.cookies = [{ value: 'token' }];
  it.ready();
  assert.equal(it.asked.length, 0, 'asking earlier would end the question of the page');
  assert.equal(it.phone.state.code, 'type');
  await it.types('K7');
  assert.deepEqual(it.sent.at(-2), { t: 'phone_typing', id: ID }, 'without the characters');
  assert.deepEqual(it.sent.at(-1), { t: 'phone_typed', id: ID, characters: 'K7', browser: F });
  assert.equal(it.phone.state.code, 'busy');
  it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
  await turn(); await turn();
  const [get, post] = it.asked;
  assert.deepEqual([get.url, get.method, get.body, post.url, post.method, post.credentials, post.redirect], [SITE + '/api/v3/flows/executor/computer-signin/', 'GET', undefined, SITE + '/api/v3/flows/executor/computer-signin/', 'POST', 'include', 'error']);
  assert.deepEqual(JSON.parse(post.body), { component: 'ak-stage-prompt', browser: F, note: NOTE, number: N });
  assert.deepEqual([post.headers.origin, post.headers['x-authentik-csrf']], [SITE, 'token']);
  for (const secret of [N, NOTE, F, 'K7']) for (const part of [get.url, post.url, JSON.stringify(get.headers), JSON.stringify(post.headers), it.log.join()]) assert.ok(!part.includes(secret));
  assert.deepEqual([it.done, it.sent.filter(m => m.t === 'phone_end'), it.phone.shows], [1, [{ t: 'phone_end', id: ID, end: 'signed_in' }], false]);
});

const lostAnswers = { 'no connection': () => { throw new Error('net::ERR_FAILED'); }, 'a time-out': () => { throw new DOMException('over', 'TimeoutError'); }, 'a page': () => [200, '<html>'], 'a proxy': () => [502, 'bad'], 'no step': () => [200, '{}'] };

test('the answer is lost, but the sign-in service says that the person is in: signed in', async t => {
  for (const [name, post] of Object.entries(lostAnswers)) {
    const it = make(t);
    it.post = post; it.me = () => [200, '{"user":{"username":"a.person"}}']; it.cookies = [{ name: 'authentik_session', value: 's', path: '/' }];
    it.ready(); await it.types('K7');
    it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
    await turn();
    assert.deepEqual([it.done, it.removed, it.sent.filter(m => m.t === 'phone_end').map(m => m.end)], [1, [], ['signed_in']], name);
    assert.deepEqual(it.whos.map(a => [a.url, a.method]), [[SITE + '/api/v3/core/users/me/', 'GET'], [SITE + '/api/v3/core/users/me/', 'GET']], 'before, and once after');
    assert.ok(it.whos.every(a => a.signal && a.body === undefined));
    t.mock.timers.reset();
  }
});

test('somebody was in there before already, or nobody could say so: a lost answer is no sign-in', async t => {
  for (const before of [() => [200, '{"user":{"username":"another.person"}}'], () => [502, 'bad'], lostAnswers['no connection']]) {
    const it = make(t);
    it.before = before; it.me = () => [200, '{"user":{"username":"another.person"}}']; it.post = lostAnswers['no connection']; it.cookies = [{ name: 'authentik_session', value: 's', path: '/' }];
    it.ready(); await it.types('K7');
    it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
    await turn(); await turn();
    assert.deepEqual([it.done, it.phone.state.code, it.removed.length], [0, 'failed', 1]);
    t.mock.timers.reset();
  }
});

test('the answer is lost and nobody is in, or nobody can say: the service\'s cookies go first, then "Not signed in"', async t => {
  for (const [name, post] of Object.entries(lostAnswers)) for (const me of [() => [403, '{}'], () => [200, '{"user":{}}'], () => [200, '<html>'], lostAnswers['no connection']]) {
    const it = make(t), order = [];
    it.post = post; it.me = me; it.cookies = [{ name: 'authentik_session', value: 's', path: '/' }, { name: core.clientCookie({ sign_in_site: SITE, deskOrigin: 'https://desk.example.com' }).name, value: 'desktop', path: '/' }, { name: 'other', value: 's', path: '/if/' }];
    const send = it.phone.send; it.phone.send = m => { if (m.t === 'phone_end') order.push(it.removed.length, it.phone.state.code); send(m); };
    it.ready(); await it.types('K7');
    it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
    await turn();
    assert.deepEqual([it.done, it.phone.state.code, order], [0, 'failed', [2, 'busy']], name);
    assert.deepEqual(it.removed, [[SITE + '/', 'authentik_session'], [SITE + '/if/', 'other']]);
    assert.deepEqual(it.sent.filter(m => m.t === 'phone_end').map(m => m.end), ['failed']);
    t.mock.timers.reset();
  }
});

test('the time ran out, or the node ended, while the sign-in service was asked: that login goes too', async t => {
  for (const ends of [it => it.phone.said({ t: 'phone_refused', id: ID, why: 'failed' }), it => it.phone.lost()]) {
    const it = make(t);
    it.cookies = [{ name: 'authentik_session', value: 's', path: '/' }];
    it.ready(); await it.types('K7');
    it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
    ends(it);
    assert.equal(it.phone.state.code, 'busy', 'no word before it is true');
    await turn();
    assert.deepEqual([it.done, it.phone.state.code, it.removed.length], [0, 'failed', 1]);
    t.mock.timers.reset();
  }
});

test('a page is told only what it shows: never the note, the number, the characters or F', async t => {
  const it = make(t), shown = [], keep = it.phone.refresh;
  it.phone.refresh = () => { shown.push(JSON.stringify(it.phone.state)); keep(); };
  it.ready(); await it.types('K7');
  it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
  await turn(); await turn();
  assert.equal(it.done, 1);
  assert.ok(shown.length >= 3);
  for (const s of shown) {
    assert.deepEqual(Object.keys(JSON.parse(s)).filter(k => !['code', 'hears', 'quiet', 'id', 'left'].includes(k)), []);
    for (const secret of [N, NOTE, F, 'K7']) assert.ok(!s.includes(secret), s);
  }
});

test('every no and every error signs nobody in, and the page goes on', async t => {
  const fails = () => { throw new Error('net::ERR_FAILED ' + N + NOTE + F); };
  for (const [name, post] of Object.entries({ denied: () => [200, '{"component":"ak-stage-access-denied"}'], 'asked again': () => [200, step({ response_errors: {} })], 'no text': () => [200, ''], 'a page': () => [200, '<html>'], 'an array': () => [200, '[]'],
    'status 500': () => [500, '{"component":"xak-flow-redirect"}'], 'no connection': fails })) {
    const it = make(t);
    it.post = post;
    it.ready(); await it.types('K7');
    it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
    await turn(); await turn();
    assert.deepEqual([it.done, it.phone.state.code, it.sent.filter(m => m.t === 'phone_end')], [0, 'failed', [{ t: 'phone_end', id: ID, end: 'failed' }]], name);
    assert.ok(![N, NOTE, F, 'K7'].some(x => it.log.join().includes(x)), name);
    it.field();
    assert.equal(it.phone.state.code, 'type', 'another start');
    it.phone.said({ t: 'phone_closed', id: ID });
    it.phone.qr();
    assert.equal(it.reloads, 1, 'and the QR, with a new question');
    t.mock.timers.reset();
  }
  for (const get of [() => [200, '{}'], () => [403, step()], () => [200, step({ fields: [{ field_key: 'browser', initial_value: F }] })], () => [200, step({ fields: [{ field_key: 'browser', initial_value: 'x' }, { field_key: 'note' }, { field_key: 'number' }] })], fails]) {
    const it = make(t);
    it.get = get;
    it.ready(); await it.types('K7');
    assert.equal(it.sent.at(-1).browser, '', 'the node ends it');
    it.phone.said({ t: 'phone_refused', id: ID, why: 'failed' });
    assert.deepEqual([it.phone.state.code, it.asked.length], ['failed', 1]);
    t.mock.timers.reset();
  }
});

test('the time ends without a word for who typed nothing, and with one for who typed', async t => {
  const it = make(t);
  it.ready(); it.field();
  it.phone.said({ t: 'phone_closed', id: ID });
  assert.equal(it.phone.state.code, 'rest');
  it.field();
  await it.types('K7');
  it.phone.said({ t: 'phone_closed', id: ID });
  assert.deepEqual([it.phone.state.code, it.done], ['failed', 0]);
  it.field();
  assert.equal(it.phone.state.code, 'type', 'and the next start is as any other');
});

test('what the node says about a start: its own one only, and each once', async t => {
  const it = make(t);
  it.ready();
  for (const line of [{ t: 'phone_note', id: ID, note: NOTE, number: N }, { t: 'phone_closed', id: 'other' }, { t: 'phone_refused', id: 'other', why: 'failed' }]) it.phone.said(line);
  await turn();
  assert.deepEqual([it.phone.state.code, it.asked.length], ['type', 0], 'a note before the typing is no note');
  it.phone.said({ t: 'phone_closed', id: ID });
  assert.equal(it.phone.state.code, 'rest');
  it.field();
  await it.types('K7'); await it.types('K8');
  assert.equal(it.sent.filter(m => m.t === 'phone_typed').length, 1);
  it.phone.said({ t: 'phone_refused', id: ID, why: 'wrong_code' });
  assert.equal(it.phone.state.code, 'wrong');
  it.phone.said({ t: 'phone_note', id: ID, note: NOTE, number: N });
  await turn();
  assert.equal(it.asked.length, 1);
});

test('no key counts after the time, and no other character', async t => {
  const it = make(t);
  it.ready();
  for (const text of ['', 'K', 'k7', 'K77', 'O0', 'L1', 'I2']) await it.types(text);
  it.at += 15000;
  await it.types('K7');
  assert.deepEqual([it.asked.length, it.sent.some(m => m.t === 'phone_typed')], [0, false]);
});

test('it listens only with the sign-in page in front; what runs is not ended by a look away', async t => {
  const it = make(t), at = () => it.sent.filter(m => m.t === 'phone').map(m => m.at);
  it.ready();
  assert.deepEqual(at(), ['held']);
  it.there = false; it.phone.look();      // locked, or put away
  assert.deepEqual([at(), it.phone.types], [['held', 'page'], false]);
  it.there = true; it.phone.look(); it.field();
  await it.types('K7');
  it.there = false; it.phone.look();
  assert.deepEqual(at(), ['held', 'page', 'held']);
  it.near = false; it.phone.look();
  assert.equal(at().at(-1), '');
});

test('the node ends: a start that runs has failed, and the next node is told where the person is', async t => {
  const it = make(t);
  it.ready(); await it.types('K7');
  it.phone.lost();
  assert.deepEqual([it.phone.state.code, it.phone.state.hears], ['failed', false]);
  assert.deepEqual(it.sent.at(-1), { t: 'phone', at: 'held' });
});

test('F and the end, from the service\'s own words only', () => {
  assert.equal(browserOf(200, step()), F);
  for (const [s, x] of [[500, step()], [200, ''], [200, 'null'], [200, '[]'], [200, step({ component: 'ak-stage-access-denied' })], [200, step({ fields: null })]]) assert.equal(browserOf(s, x), '');
  assert.equal(signedIn(200, '{"component":"xak-flow-redirect"}'), true);
  for (const [s, x] of [[302, '{"component":"xak-flow-redirect"}'], [200, '{}'], [200, 'null']]) assert.equal(signedIn(s, x), false);
});

test('lines of the node and words of the page that are let in', () => {
  const line = o => core.parseNodeLine(JSON.stringify(o));
  for (const ok of [{ t: 'phone_way', on: true, known: true }, { t: 'phone_hears' }, { t: 'phone_quiet', on: true }, { t: 'phone_deaf', why: 'no_radio' }, { t: 'phone_window', id: ID, seconds: 15 }, { t: 'phone_note', id: ID, note: NOTE, number: N }]) assert.deepEqual(line(ok), ok);
  for (const no of [{ t: 'phone_way', on: 1, known: true }, { t: 'phone_window', id: ID, seconds: 0 }, { t: 'phone_window', id: 'x', seconds: 5 }, { t: 'phone_note', id: ID, note: NOTE, number: 'x' }, { t: 'phone_note', id: ID, note: 'x'.repeat(1001), number: N }, { t: 'phone_closed' }]) assert.equal(line(no), null);
  assert.deepEqual(core.parsePageCall('phone', 'act', ['typed', 'K7']), { what: 'act', act: 'typed', id: 'K7' });
  assert.deepEqual(core.parsePageCall('phone', 'act', ['qr']), { what: 'act', act: 'qr' });
  assert.equal(core.parsePageCall('find', 'act', ['qr']), null);
});

// ---- the hold in the page: the real src/preload-desk.js with a stand-in for Electron -----------------------------------

function pageAt(origin, { signin = SITE, holds = true, main = true } = {}) {
  const sent = [], heard = {}, gets = [], credentials = { get: async o => { gets.push(o); return o; }, create: async o => o }, before = credentials.get;
  class RTC { setConfiguration() {} getConfiguration() {} get signalingState() { return ''; } }
  const page = { Blob, URL, atob, performance, setTimeout, setInterval() {}, addEventListener() {}, AbortController, location: { origin }, origin, navigator: { credentials }, process: { argv: ['--wc=' + btoa(JSON.stringify({ desk: 'https://desk.example.com', chat: '', version: '1', signin }))], isMainFrame: main },
    HTMLVideoElement: class {}, Document: class {}, RTCPeerConnection: RTC, ResizeObserver: class { observe() {} }, document: { getElementById: () => null, querySelector: () => null }, open() {}, sessionStorage: { getItem: () => null, setItem() {}, clear() {} } };
  page.window = page.self = page.top = page;
  page.require = () => ({ contextBridge: { executeInMainWorld: ({ func, args }) => func(...args) }, ipcRenderer: { send: (...x) => sent.push(x[0]), sendSync: name => { sent.push(name); return name === 'wc-phone-holds' ? holds : 0; }, on: (name, fn) => { heard[name] = fn; } } });
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../src/preload-desk.js'), 'utf8'), page);
  return { credentials, gets, sent, heard, before };
}

test('the page\'s question waits for "Show QR" and is then asked as it was', async () => {
  const p = pageAt(SITE), o = { publicKey: { challenge: 1 } }, answer = p.credentials.get(o);
  await turn();
  assert.deepEqual([p.gets.length, p.sent.filter(x => x === 'wc-phone-asked').length, p.sent.includes('wc-passkey')], [0, 1, false]);
  p.heard['wc-phone']();
  assert.equal(await answer, o);
  await p.credentials.get(o);
  assert.deepEqual([p.gets.length, p.gets[0] === o, p.sent.filter(x => x === 'wc-phone-asked').length], [2, true, 1]);
});

test('a page that gives its question up, and questions of another kind', async () => {
  const p = pageAt(SITE), stop = new AbortController();
  const answer = p.credentials.get({ publicKey: {}, signal: stop.signal });
  stop.abort(new Error('enough'));
  await assert.rejects(answer, /enough/);
  p.heard['wc-phone']();
  assert.equal(p.gets.length, 0);
  const q = pageAt(SITE);
  await q.credentials.get({ publicKey: {}, mediation: 'conditional' });
  await q.credentials.get({ password: true });
  assert.equal(q.gets.length, 2);
});

test('with the way off, on any other address and in a frame the page is not touched at all', async () => {
  for (const [origin, more] of [[SITE, { holds: false }], [SITE, { signin: '' }], [SITE, { main: false }], ['https://desk.example.com', {}], ['https://app.example.com', {}], ['https://sso.example.com.evil.example', {}]]) {
    const p = pageAt(origin, more);
    assert.equal(!!p.heard['wc-phone'], false);
    await p.credentials.get({ publicKey: {} });
    assert.deepEqual([p.gets.length, p.sent.includes('wc-phone-asked')], [1, false]);
    if (origin !== SITE || more.holds !== false) assert.ok(!p.sent.includes('wc-phone-holds'), 'not even asked');
  }
});
