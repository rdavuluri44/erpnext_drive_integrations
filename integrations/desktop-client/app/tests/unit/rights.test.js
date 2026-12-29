'use strict';
// Full rights inside our one window: src/rights.js itself with a stand-in for the engine, and its clock. No window, no network. Written with AI assistance (Claude).
const test = require('node:test'), assert = require('node:assert/strict');
const Module = require('node:module'), { EventEmitter } = require('node:events');

const nothing = () => {}, made = [], views = [], asks = [];
class View {
  constructor({ webPreferences }) {
    this.prefs = webPreferences;
    this.webContents = Object.assign(new EventEmitter(), { loaded: [], gone: false, isDestroyed() { return this.gone; }, close() { this.gone = true; }, async loadURL(a) { this.loaded.push(a); }, setWebRTCIPHandlingPolicy: nothing, setWindowOpenHandler(f) { this.opens = f; } });
    views.push(this);
  }
  setBackgroundColor() {}
}
const session = { fromPartition(name, how) {
  const s = Object.assign(new EventEmitter(), { name, how, set: [], cleared: 0, cookies: { set: async c => { s.set.push(c); } }, webRequest: { onBeforeRequest(f) { s.before = f; }, onBeforeSendHeaders(f) { s.sends = f; }, onHeadersReceived(f) { s.answers = f; } },
    setSpellCheckerEnabled: nothing, setDownloadPath: nothing, registerPreloadScript: nothing, setPermissionRequestHandler(f) { s.asks = f; }, setPermissionCheckHandler(f) { s.checks = f; }, setDisplayMediaRequestHandler: nothing,
    clearData: async () => { s.cleared++; }, clearStorageData: async () => {}, clearCache: async () => {}, clearAuthCache: async () => {}, clearHostResolverCache: async () => {}, closeAllConnections: async () => {} });
  made.push(s);
  return s;
} };
const load = Module._load;
Module._load = function (name, ...more) {
  if (name === 'electron') return { WebContentsView: View, session };
  if (name === './files.js') return { Files: class { constructor(wc, ask) { asks.push(ask); } async start() {} end() {} } };
  return load.call(this, name, ...more);
};
const { Rights } = require('../../src/rights.js'), { RightsTime, parseDeskCall } = require('../../src/core.js');

const SITE = 'https://sso.example.com', wait = ms => new Promise(d => setTimeout(d, ms));
function make(more) {
  made.length = views.length = asks.length = 0;
  const told = [], out = { now: 1000, told, removed: [], r: null };
  out.r = new Rights({ config: { sign_in_site: SITE, deskOrigin: 'https://erp.example.com', hostNames: [] }, log: nothing, now: () => out.now, tell: e => { told.push(e); }, layout: nothing, changed: nothing, strip: nothing,
    removeView: v => out.removed.push(v), onKey: nothing, boxes: nothing, ground: () => '#121821', proxy: async () => {}, dropFolder: '.', ...more });
  return out;
}

test('the time: nobody makes it longer, and it ends without a word too', () => {
  const t = new RightsTime(0), min = 60000;
  assert.deepEqual([t.left(0), t.asks(0), t.asks(9999), t.asks(10000)], [null, true, false, true]);
  t.told(null, 10000);
  assert.equal(t.left(10000), null);
  t.told(1800, 20000);
  assert.deepEqual([t.left(20000), t.left(21500), t.asks(69999), t.asks(70000)], [1800, 1799, false, true]);
  assert.deepEqual([t.asks(79999), t.asks(80000)], [false, true], 'no answer: soon again, not only after a minute');
  t.told(3600, 30000);
  assert.equal(t.left(30000), 1790, 'a longer answer counts for nothing');
  t.told(5, 30000);
  assert.deepEqual([t.over(34999), t.over(35000), t.left(99999)], [false, true, 0]);
  assert.deepEqual([new RightsTime(0).over(90 * min - 1), new RightsTime(0).over(90 * min)], [false, true]);
});

test('what the Desk may say of it: a case and seconds, never an address', () => {
  assert.deepEqual(parseDeskCall('rights.open', [1, 'FR-0001']), { what: 'rights.open', n: 1, id: 'FR-0001' });
  assert.deepEqual(parseDeskCall('rights.time', ['a', null]), { what: 'rights.time', id: 'a', left: null });
  assert.deepEqual(parseDeskCall('rights.time', ['a', 90]), { what: 'rights.time', id: 'a', left: 90 });
  assert.deepEqual(parseDeskCall('rights.show', []), { what: 'rights.show' });
  for (const [name, ...a] of [['rights.open', 1, 'https://x.example.com'], ['rights.open', 1, ''], ['rights.open', 0, 'a'], ['rights.open', 'a'], ['rights.time', 'a', -1], ['rights.time', 'a', 3601], ['rights.time', 'a', 1.5], ['rights.time', 'a'], ['rights.close'], ['rights.show', 1]])
    assert.equal(parseDeskCall(name, a), null, name + JSON.stringify(a));
});

test('it opens the sign-in service only, in a session of its own that is new each time', async () => {
  const { r } = make();
  assert.equal(r.open('C1'), '');
  await wait(5);
  assert.deepEqual(views[0].webContents.loaded, [SITE + '/flows/-/default/authentication/?next=%2Fif%2Fflow%2Ffull-rights%2F']);
  assert.ok(!made[0].name.startsWith('persist:') && made[0].how.cache === false && made[0].set.length === 1);
  r.open('C1');
  assert.equal(views.length, 1, 'the same one comes back');
  await r.wipe();
  r.open('C2');
  assert.notEqual(made[1].name, made[0].name);
  assert.deepEqual([made[0].cleared > 0, made[1].cleared, views[0].webContents.gone], [true, 0, true]);
  assert.equal(make({ config: { sign_in_site: '', deskOrigin: 'https://erp.example.com' } }).r.open('C1'), 'not_here');
});

test('nothing else is reached, and nothing goes in or out as a file', () => {
  const { r } = make();
  r.open('C1');
  const [s] = made, { webContents: wc } = views[0], goes = (url, resourceType = 'xhr', uploadData) => { let a; s.before({ url, resourceType, uploadData }, x => { a = !x.cancel; }); return a; };
  assert.deepEqual([SITE + '/x', 'wss://sso.example.com/ws', 'data:image/png;base64,', 'blob:' + SITE + '/1'].map(u => goes(u)), [true, true, true, true]);
  assert.deepEqual(['https://erp.example.com/', 'http://sso.example.com/', 'https://sso.example.com.evil.net/', 'https://sso.example.com:8443/', 'file:///c:/x', 'wss://other.example.com/'].map(u => goes(u)), Array(6).fill(false));
  assert.deepEqual([goes('data:text/html,x', 'mainFrame'), goes(SITE + '/x', 'xhr', [{ file: 'c:/x' }])], [false, false]);
  let sent; s.sends({ requestHeaders: { 'Service-Worker': 'script' } }, x => { sent = x.cancel; });
  assert.equal(sent, true);
  for (const name of ['will-frame-navigate', 'will-redirect']) for (const [url, stays] of [['https://erp.example.com/', true], [SITE + '/if/flow/full-rights/', false]]) { let no = false; wc.emit(name, { url, preventDefault() { no = true; } }); assert.equal(no, stays, name + url); }
  assert.deepEqual(wc.opens({ url: SITE }), { action: 'deny' });
  for (const [name, yes] of [['clipboard-sanitized-write', true], ['clipboard-read', false], ['media', false], ['display-capture', false], ['notifications', false], ['fileSystem', false]]) { let a; s.asks(wc, name, x => { a = x; }); assert.deepEqual([a, s.checks(wc, name)], [yes, yes], name); }
  assert.equal(asks[0].may('x'), false);
  let ended = false; s.emit('will-download', { preventDefault() { ended = true; } });
  assert.ok(ended);
});

test('the button: the server first, then the space goes, also without an answer', async () => {
  const { r, told } = make();
  r.open('C1');
  r.told('C1', 90);
  assert.deepEqual(r.state, { code: 'time', left: '1:30' });
  r.told('another', 5);
  assert.equal(r.state.left, '1:30');
  told.length = 0;
  let done = 0;
  r.end(30, () => done++);
  r.end();
  assert.deepEqual([told, r.state.code, !!r.view], [[{ type: 'end', case: 'C1' }], 'working', true]);
  r.close('another');
  assert.ok(r.view);
  await wait(60);
  assert.deepEqual([r.view, done], [null, 1]);
  r.end(30, () => done++);
  assert.equal(done, 2, 'nothing is open: at once');
});

test('the time, a page that broke and a sign-out end it', () => {
  const o = make(), { r, told } = o;
  r.open('C1');
  r.tick();
  assert.deepEqual(told.splice(0), [{ type: 'beat', case: 'C1' }]);
  r.told('C1', 60);
  o.now += 60000;
  r.tick();
  assert.deepEqual([told.splice(0), r.view], [[{ type: 'over', case: 'C1' }], null]);
  r.open('C2');
  views[1].webContents.emit('render-process-gone', {});
  assert.deepEqual([told.splice(0), r.view], [[{ type: 'end', case: 'C2' }], null]);
  r.open('C3');
  r.wipe();
  assert.deepEqual([r.view, r.case, o.removed.length], [null, '', 3]);
});
