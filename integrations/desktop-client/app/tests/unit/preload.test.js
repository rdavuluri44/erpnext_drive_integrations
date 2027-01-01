// window.desktopClient as the Desk's page gets it: the real src/preload-desk.js, with a stand-in for Electron.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function desk(turn = 0, kept = new Map(), more = {}) {
  const sent = [], heard = {}, left = [], posts = [];
  class RTC { setConfiguration() {} getConfiguration() {} get signalingState() { return ''; } }
  class Look { observe() {} unobserve() {} }
  const page = { Blob, performance, setTimeout, URL, atob, console, process: { argv: ['--wc=' + btoa(JSON.stringify({ desk: 'https://erp.example.com', chat: '', version: '1.2.3', ...more }))], isMainFrame: true },
    HTMLVideoElement: class {}, Document: class {}, RTCPeerConnection: RTC, ResizeObserver: Look, addEventListener: (name, fn) => { if (name === 'pagehide') left.push(fn); if (name === 'message') posts.push(fn); }, location: { origin: 'https://erp.example.com' }, setInterval() {}, origin: 'https://erp.example.com',
    navigator: { credentials: { get: async o => o, create: async o => o } },
    document: { hasFocus: () => true, getElementById: () => null, querySelector: () => null }, open() {}, drawn: [], requestAnimationFrame(f) { this.drawn.push(f); } };
  page.sessionStorage = { getItem: k => (kept.has(k) ? kept.get(k) : null), setItem: (k, v) => { kept.set(k, String(v)); }, clear: () => kept.clear() };
  page.window = page.self = page.top = page;
  page.require = name => {
    assert.equal(name, 'electron');
    return { contextBridge: { executeInMainWorld: ({ func, args }) => func(...args) }, ipcRenderer: { send: (...x) => sent.push(x), sendSync: name => (name === 'wc-turn' ? turn : false), on: (name, fn) => { heard[name] = fn; } } };
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../src/preload-desk.js'), 'utf8'), page);
  const settle = () => new Promise(done => setTimeout(done, 20));
  return { page, api: page.desktopClient, sent, tell: (name, value, bytes) => heard.wc(null, name, JSON.stringify(value), bytes), settle, leave: () => left.forEach(f => f()), post: (data, more) => posts.forEach(f => f({ source: vm.runInContext('window', page), origin: 'https://erp.example.com', data, ...more })) };
}
const plain = x => JSON.parse(JSON.stringify(x));

test('files that come before the page listens all wait for it, in their order and once', async () => {
  const d = desk(), got = [], later = [];
  for (const name of ['a.pdf', 'b.pdf', 'c.pdf']) d.tell('download', { name, from: 'https://erp.example.com/x' }, Buffer.from(name));
  d.tell('download', { name: 'd.lnk', blocked: true });
  d.api.on('download', f => got.push(f));
  await d.settle();
  assert.deepEqual(got.map(f => f.name), ['a.pdf', 'b.pdf', 'c.pdf', 'd.lnk']);
  assert.equal(await got[1].blob.text(), 'b.pdf');
  d.api.on('download', f => later.push(f));
  d.tell('download', { name: 'e.pdf' }, Buffer.from('e'));
  await d.settle();
  assert.deepEqual([got.length, later.map(f => f.name)], [5, ['e.pdf']]);
});

test('what became of a report waits for the page too, every one of them', async () => {
  const d = desk(), got = [];
  for (const id of ['1', '2']) d.tell('report', { id, state: 'sent', case: 'W-' + id });
  d.api.on('report', r => got.push(r.case));
  await d.settle();
  assert.deepEqual(got, ['W-1', 'W-2']);
});

test('a call goes to the app with its name, its kind and its time', () => {
  const d = desk(), said = () => d.sent.filter(x => x[1] === 'call').map(x => JSON.parse(x[2]));
  d.api.call({ name: 'Ravi', room: false, left: 90000, more: 1 });
  d.api.call(null);
  assert.deepEqual(said(), [[{ name: 'Ravi', room: false, left: 90000 }], [null]]);
});

test('what a page keeps for this window ends with the sign-in it was made in', () => {
  const kept = new Map();
  let d = desk(3, kept);
  kept.set('who', 'one');
  d.leave();
  d = desk(3, kept);
  assert.equal(kept.get('who'), 'one', 'the same person, another page');
  kept.clear();      // a page may empty it itself
  kept.set('who', 'one');
  d.leave();
  desk(4, kept);
  assert.equal(kept.get('who'), undefined, 'after a sign-out');
});

test('the app knows while Windows asks for a passkey', async () => {
  const d = desk(), said = () => d.sent.filter(x => x[0] === 'wc-passkey').map(x => x[1]);
  await d.page.navigator.credentials.get({ password: true });
  await d.page.navigator.credentials.get({ publicKey: {}, mediation: 'conditional' });
  assert.deepEqual(said(), []);
  const open = d.page.navigator.credentials.get({ publicKey: {} });
  assert.deepEqual(said(), [true]);
  await open;
  assert.deepEqual(said(), [true, false]);
});

test('a link that comes before the page listens: the last one, once', async () => {
  const d = desk(), got = [];
  d.tell('open-link', { path: '/desk/a' });
  d.tell('open-link', { path: '/desk/b' });
  d.api.on('open-link', x => got.push(x.path));
  d.api.on('open-link', x => got.push(x.path));
  await d.settle();
  assert.deepEqual(got, ['/desk/b']);
});

test('web.open and web.give answer, each to its own call', async () => {
  const d = desk();
  const one = d.api.web.open('bank'), two = d.api.web.open('nobody'), three = d.api.web.give({ name: 'a.txt', blob: new Blob(['abc']) });
  await d.settle();
  const opens = d.sent.filter(x => x[1] === 'web.open').map(x => JSON.parse(x[2])), given = d.sent.find(x => x[0] === 'wc-give');
  assert.deepEqual(opens.map(x => x[1]), ['bank', 'nobody']);
  assert.deepEqual([given[2], Buffer.from(given[3]).toString()], ['a.txt', 'abc']);
  assert.equal(new Set([opens[0][0], opens[1][0], given[1]]).size, 3);
  d.tell('answer', { n: given[1], ok: true });
  d.tell('answer', { n: opens[1][0], ok: false, code: 'not_listed' });
  d.tell('answer', { n: opens[0][0], ok: true });
  d.tell('answer', { n: 99, ok: true });
  assert.deepEqual([await one, await two, await three].map(plain), [{ ok: true }, { ok: false, code: 'not_listed' }, { ok: true }]);
  for (const bad of [undefined, null, {}, { name: 'x' }, { name: 'x', blob: 'text' }]) assert.deepEqual(plain(await d.api.web.give(bad)), { ok: false, code: 'no_file' });
});

test('over a website only once the page is drawn, and the last word counts', async () => {
  const d = desk(), said = () => d.sent.filter(x => x[1] === 'web.over').map(x => JSON.parse(x[2])), frame = () => d.page.drawn.splice(0).forEach(f => f());
  d.page.requestAnimationFrame = f => d.page.drawn.push(f);
  const one = d.api.web.over(true);
  frame();
  assert.deepEqual(said(), []);
  frame();
  const [[n, on]] = said();
  assert.equal(on, true);
  d.tell('answer', { n, ok: true });
  assert.deepEqual(plain(await one), { ok: true });
  const two = d.api.web.over(true), three = d.api.web.over(false);
  frame();
  frame();
  assert.deepEqual(plain(await two), { ok: false, code: 'not_now' });
  assert.deepEqual(said().map(x => x[1]), [true, false], 'the first never comes after it');
  d.tell('answer', { n: said()[1][0], ok: true });
  assert.deepEqual(plain(await three), { ok: true });
});

test('what ends a popup is heard without the keyboard too, other words are not', () => {
  const d = desk(), got = [];
  d.api.on('key', k => got.push(k));
  d.page.document.hasFocus = () => false;
  for (const k of ['app-next', 'left', 'ctrl-up', 'cancel']) d.tell('key', k);
  assert.deepEqual(got, ['ctrl-up', 'cancel']);
  assert.deepEqual(plain(d.api.can), ['lock', 'keys-1225', 'web', 'support', 'over-web', 'put-away', 'report']);
  assert.equal(d.api.rights, undefined);
});

test("a key with an id: the answer of the Desk's own page goes to the app, and nobody else's", () => {
  const d = desk(), got = [], said = () => plain(d.sent).filter(x => /^(takesKeys|keyTaken)$/.test(x[1])).map(x => [x[1], ...JSON.parse(x[2])]);
  d.api.on('key', k => got.push(k));
  for (const more of [{ source: {} }, { origin: 'https://app.example.com' }]) { d.post({ source: 'desk', type: 'hello', can: ['key-taken'] }, more); d.post({ source: 'desk', type: 'key-taken', id: 'k1' }, more); }
  for (const bad of [null, 'text', {}, { source: 'thinclient', type: 'key-taken', id: 'k1' }, { source: 'desk', type: 'hello' }, { source: 'desk', type: 'key-taken' }, { source: 'desk', type: 'key-taken', id: 1 }]) d.post(bad);
  assert.deepEqual(said(), []);
  d.post({ source: 'desk', type: 'hello', can: ['key-taken'] });
  d.tell('key', { key: 'app-next', id: 'k1' });
  d.tell('hold', { n: '1', box: false, key: 'app-previous', id: 'k2' });
  d.tell('hold', { n: '2', box: false, key: 'app-next' });
  assert.deepEqual(plain(got), [{ key: 'app-next', id: 'k1' }, { key: 'app-previous', id: 'k2' }, 'app-next']);
  assert.deepEqual(said(), [['takesKeys']], 'the Desk answers, not its getting there');
  d.post({ source: 'desk', type: 'key-taken', id: 'k1' });
  assert.deepEqual(said(), [['takesKeys'], ['keyTaken', 'k1']]);
  d.page.document.hasFocus = () => false;      // a print window or picker of the engine has the keyboard: the Desk gets nothing, and the page does not hang
  d.tell('key', { key: 'app-next', id: 'k3' });
  d.tell('hold', { n: '3', box: false, key: 'app-next', id: 'k4' });
  d.tell('key', 'app-next');
  assert.deepEqual([got.length, said().slice(2)], [3, [['keyTaken', 'k3'], ['keyTaken', 'k4']]]);
});

test('full rights: only where the program has a sign-in service, and no address goes with it', async () => {
  const d = desk(0, new Map(), { rights: true }), got = [];
  assert.ok(d.api.can.includes('full-rights') && Object.isFrozen(d.api.rights));
  d.api.rights.on('rights', e => got.push(e));
  d.tell('rights', { type: 'beat', case: 'C1' });
  assert.deepEqual(plain(got), [{ type: 'beat', case: 'C1' }]);
  const opened = d.api.rights.open('C1');
  d.api.rights.time('C1', null);
  d.api.rights.close('C1');
  const said = plain(d.sent).filter(x => String(x[1]).startsWith('rights.')).map(x => x.slice(1));
  assert.deepEqual(said.map(x => x[0]), ['rights.open', 'rights.time', 'rights.close']);
  d.tell('answer', { n: JSON.parse(said[0][1])[0], ok: true });
  assert.deepEqual(plain(await opened), { ok: true });
});
