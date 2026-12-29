'use strict';
// The Web window's clearing, with a stand-in for the engine: src/outside.js itself, no window and no network. Written with AI assistance (Claude).
const test = require('node:test'), assert = require('node:assert');
const path = require('node:path'), Module = require('node:module'), { EventEmitter } = require('node:events');

const sessions = [], views = [];
let clears = () => Promise.resolve(), way = () => Promise.resolve();
const nothing = () => {}, wait = ms => new Promise(d => setTimeout(d, ms));
const makeSession = name => Object.assign(new EventEmitter(), {
  name, cleared: 0, webRequest: { onBeforeRequest: nothing, onBeforeSendHeaders: nothing, onHeadersReceived: nothing },
  setProxy() { return way(); }, setSpellCheckerEnabled: nothing, setDownloadPath: nothing, registerPreloadScript: nothing, setPermissionRequestHandler(h) { this.asks = h; }, setPermissionCheckHandler: nothing, setDisplayMediaRequestHandler: nothing,
  clearData() { this.cleared++; return clears(this); }, clearStorageData: async () => {}, clearCache: async () => {}, clearAuthCache: async () => {}, clearHostResolverCache: async () => {}, closeAllConnections: async () => {},
});
class View {
  setBackgroundColor(c) { this.grounds.push(c); }
  constructor({ webPreferences }) {
    this.session = webPreferences.session;
    this.webContents = Object.assign(new EventEmitter(), { loaded: [], gone: false, getURL() { return this.at || ''; }, isDestroyed() { return this.gone; }, close() { this.gone = true; this.emit('destroyed'); }, async loadURL(a) { this.loaded.push(a); }, setWebRTCIPHandlingPolicy: nothing, setWindowOpenHandler(h) { this.asks = h; },
      busy: false, isLoading() { return this.busy; }, did: [], reload() { this.did.push('reload'); }, stop() { this.did.push('stop'); } });
    const wc = this.webContents, all = wc.past = [], did = wc.did;
    wc.navigationHistory = { now: -1, getActiveIndex() { return this.now; }, length: () => all.length, getEntryAtIndex: i => ({ url: all[i] }), goBack() { did.push('back'); }, goForward() { did.push('forward'); } };
    views.push(this);
    this.grounds = [];
  }
}
const ipcMain = new EventEmitter();
const engine = { WebContentsView: View, dialog: {}, ipcMain, session: { fromPartition(name) { let s = sessions.find(x => x.name === name); if (!s) sessions.push(s = makeSession(name)); return s; } } };
const load = Module._load;
Module._load = function (name, ...more) {
  if (name === 'electron') return engine;
  if (name === './files.js') return { Files: class { sent = Promise.resolve(); async start() {} end() {} }, again: async () => null };
  return load.call(this, name, ...more);
};
const { Outside, ANSWER_FOR } = require('../../src/outside.js');

const bank = { id: 'bank', name: 'Example Bank', url: 'https://bank.example.net/', hosts: ['bank.example.net'], media: false, upload: false, download: false };
async function make(t) {
  sessions.length = views.length = 0;
  clears = way = () => Promise.resolve();
  ipcMain.removeAllListeners();
  const log = [], told = [], o = new Outside({ config: { hostNames: [], deskHost: 'erp.example.com', sites: [] }, log: x => log.push(x), ownLink: a => { const ok = !a.endsWith('/login'); if (ok) told.push({ own: a }); return ok; }, ground: () => '#121821', layout: nothing, tell: x => { if (told.away) return false; told.push(x); }, removeView: nothing, emptyDrop: nothing, calm: () => true, window: () => null, onKey: nothing, fit: nothing },
    { never: path.join(__dirname, '../../../../../erpnext_drive_integrations/thinclient_sessions/web_never.json'), dropFolder: '.' });
  await o.start();
  t.after(() => o.filter.stop());
  const opens = async () => { assert.ok(o.setSites([bank])); assert.equal(o.open('bank'), ''); await wait(20); return views[views.length - 1]; };
  return { o, log, told, opens };
}

test('the next person never gets the session of the last one, however long its clearing takes', async t => {
  const { o, opens } = await make(t);
  const first = await opens();
  let done = false;
  clears = () => wait(300);
  const wiped = o.wipe().then(() => { done = true; });
  const second = await opens();
  assert.notEqual(second.session, first.session);
  assert.ok(first.webContents.gone && !done && second.webContents.loaded.length === 1);
  await wiped;
  assert.equal(first.session.cleared, 1);
  assert.equal(second.session.cleared, 0, 'and what the next one does stays');
  assert.equal(ipcMain.listenerCount('wc-dialog'), 1, 'its questions are answered once');
});

test('a clearing that fails is said, and tried again until it is done', async t => {
  const { o, log, opens } = await make(t);
  const { session } = await opens();
  clears = () => Promise.reject(new Error('no'));
  await assert.rejects(o.wipe());
  assert.ok(log.includes('web: what the websites kept is not cleared'), log.join('\n'));
  await assert.rejects(o.wipe());
  clears = () => Promise.resolve();
  await o.wipe();
  await o.wipe();
  assert.equal(session.cleared, 3);
});

test('one that never ends does not say that it is done', async t => {
  const { o, opens } = await make(t);
  await opens();
  clears = () => new Promise(() => {});
  assert.equal(await Promise.race([o.wipe().then(() => 'done'), wait(100).then(() => 'waits')]), 'waits');
});

test('a page that is being closed opens no window', async t => {
  const { o, opens } = await make(t);
  const { webContents } = await opens(), asks = () => webContents.asks({ url: 'https://bank.example.net/more' }).action;
  assert.equal(asks(), 'allow');
  o.close('bank');
  assert.equal(asks(), 'deny');
  await opens();
  assert.equal(asks(), 'deny', 'also when the site is open again');
});

test('a session that nobody used stays, and a website waits for its way out', async t => {
  const { o, opens } = await make(t);
  await o.wipe();
  await o.wipe();
  assert.equal(sessions.length, 1);
  await opens();
  let ready;
  way = () => new Promise(d => { ready = d; });
  await o.wipe();
  const view = await opens();
  assert.deepEqual(view.webContents.loaded, [], 'nothing goes around the filter');
  ready();
  await wait(20);
  assert.equal(view.webContents.loaded.length, 1);
  way = () => Promise.reject(new Error('no'));
  await o.wipe();
  assert.deepEqual((await opens()).webContents.loaded, []);
});

// ---- a typed address, and the question for a website that is not on the list ----

const goes = (view, url) => { let stopped = false; view.webContents.emit('will-frame-navigate', { url, isMainFrame: true, preventDefault: () => { stopped = true; } }); return stopped; };
const clicks = view => view.webContents.emit('input-event', {}, { type: 'mouseDown' });
const asksOf = told => told.filter(x => x.type === 'ask');

test('a typed address on the list opens in that tab, by https', async t => {
  const { o, told, opens } = await make(t);
  await opens();
  o.show();
  o.newTab();
  assert.equal(o.front, null, 'our own page is in front');
  assert.deepEqual([o.state.page.kind, o.state.tabs.length], ['new', 2]);
  o.newTab();
  assert.equal(o.state.tabs.length, 2, 'the empty one is taken again');
  o.go('bank.example.net/a?b=1#c');
  await wait(20);
  assert.deepEqual(views[views.length - 1].webContents.loaded, ['https://bank.example.net/a?b=1']);
  assert.ok(o.front && !o.state.page);
  o.newTab();
  o.go('http://bank.example.net/x');
  await wait(20);
  assert.deepEqual(views[views.length - 1].webContents.loaded, ['https://bank.example.net/x']);
  assert.deepEqual(asksOf(told), []);
});

test('one that is not on the list: asked for with the full address, answered once', async t => {
  const { o, log, told, opens } = await make(t);
  await opens();
  o.show();
  o.newTab();
  o.go('other.example.org/form?id=7#part');
  const [first] = asksOf(told);
  assert.deepEqual({ ...first, id: '' }, { type: 'ask', id: '', url: 'https://other.example.org/form?id=7' });
  assert.equal(o.state.page.state, 'form');
  o.answered(first.id, 'no_reason');
  assert.equal(o.state.page.state, 'form');
  o.ask('   ');
  assert.equal(asksOf(told).length, 1, 'no reason, no question');
  o.ask(' For the tender ');
  const second = asksOf(told)[1];
  assert.deepEqual([second.reason, second.url, second.from_url], ['For the tender', first.url, undefined]);
  o.answered(first.id, 'never');
  assert.equal(o.state.page.state, 'sending', 'an old question is not answered twice');
  o.answered(second.id, 'sent');
  assert.equal(o.state.page.state, 'sent');
  o.answered(second.id, 'never');
  assert.equal(o.state.page.state, 'sent');
  assert.ok(!log.some(x => /example/.test(x)), log.join());
});

test('the other answers', async t => {
  const { o, told, opens } = await make(t);
  await opens();
  o.show();
  for (const [said, reason, state] of [['waiting', '', 'sent'], ['never', '', 'never'], ['too_many', 'x', 'too_many'], ['failed', '', 'form'], ['failed', 'x', 'failed'], ['not_address', 'x', 'never']]) {
    o.newTab();
    o.go('other.example.org');
    if (reason) o.ask(reason);
    o.answered(asksOf(told).pop().id, said);
    assert.equal(o.state.page.state, state, said);
    o.close(o.state.active);
  }
  o.newTab();
  o.go('other.example.org/a');
  o.answered(asksOf(told).pop().id, 'allowed');
  assert.equal(o.state.page.state, 'opening');
  o.setSites([bank, { ...bank, id: 'other', name: 'Other', url: 'https://other.example.org/', hosts: ['other.example.org'] }]);
  await wait(20);
  assert.deepEqual(views[views.length - 1].webContents.loaded, ['https://other.example.org/a']);
  assert.equal(o.state.page, null);
});

test('what is no address, and what nobody can allow, is asked of nobody', async t => {
  const { o, log, told, opens } = await make(t);
  await opens();
  o.show();
  o.newTab();
  let wrong = 0;
  for (const text of ['cheap flights', 'javascript:alert(1)', 'file:///c:/x', 'https://me:secret@other.example.org/', 'other.example.org/' + 'x'.repeat(2000), 'http://', 'erp', 'https://erp.example.com/login', '192.168.1.1', 'https://[::1]/', 'localhost']) {
    o.go(text);
    assert.deepEqual([o.state.page.kind, o.state.page.wrong], ['new', ++wrong], text);
  }
  o.go('other.example.org:8443');
  assert.deepEqual([o.state.page.kind, o.state.page.state], ['ask', 'never']);
  assert.ok(!/flights|secret|example/.test(log.join()), log.join());
  assert.deepEqual(asksOf(told), []);
});

test('a link from a website: our question in its tab after a click, one for each click, and nothing is sent by itself', async t => {
  const { o, told, opens } = await make(t);
  const view = await opens();
  o.show();
  view.webContents.at = 'https://bank.example.net/list?token=1';
  assert.ok(goes(view, 'https://other.example.org/x?y=1'));
  assert.equal(o.state.page, null, 'a script alone gets no page of ours');
  assert.deepEqual(told.filter(x => x.type === 'blocked'), [{ type: 'blocked', host: 'other.example.org' }]);
  clicks(view);
  for (let n = 0; n < 100; n++) { goes(view, `https://other${n}.example.org/x?y=1`); view.webContents.asks({ url: `https://more${n}.example.org/` }); }
  assert.deepEqual([o.state.tabs.length, o.state.page.url, o.state.page.state], [1, 'https://other0.example.org/x?y=1', 'form']);
  assert.deepEqual(asksOf(told), [], 'nothing is sent before the person says so');
  o.ask('For work');
  assert.deepEqual({ ...asksOf(told)[0], id: '' }, { type: 'ask', id: '', url: 'https://other0.example.org/x?y=1', from_url: 'https://bank.example.net/list', reason: 'For work' });
  assert.equal(o.state.page.back, true);
  o.askCancel();
  assert.equal(o.front, view, 'Cancel goes back to the website');
  goes(view, 'https://other.example.org/again');
  assert.equal(o.state.page, null, 'the click is used up');
});

test('nothing typed stays after the sign-out, and a late answer counts for nothing', async t => {
  const { o, told, opens } = await make(t);
  await opens();
  o.show();
  o.newTab();
  o.go('other.example.org/secret');
  const { id } = asksOf(told)[0];
  await o.wipe();
  assert.deepEqual([o.state.tabs, o.state.page, o.shown], [[], null, false]);
  o.answered(id, 'allowed');
  assert.deepEqual(o.state.tabs, []);
});

test('no answer in time: that is said, the person may ask again, and a late answer still counts', async t => {
  const { o, told, opens } = await make(t);
  await opens();
  o.show();
  o.newTab();
  t.mock.timers.enable({ apis: ['setTimeout'] });
  o.go('other.example.org');
  o.ask('For work');
  t.mock.timers.tick(ANSWER_FOR - 1);
  assert.equal(o.state.page.state, 'sending');
  t.mock.timers.tick(1);
  assert.equal(o.state.page.state, 'unanswered');
  o.ask('For work');
  assert.equal(o.state.page.state, 'sending');
  t.mock.timers.tick(ANSWER_FOR);
  assert.equal(o.state.page.state, 'unanswered');
  const { id } = asksOf(told).pop();
  o.answered(id, 'sent');
  assert.deepEqual([o.state.page.state, o.state.page.back], ['sent', false], 'typed in a new tab: nothing is behind it');
});

test('no Desk to tell: nothing was sent, and that is said at once', async t => {
  const { o, told, opens } = await make(t);
  await opens();
  o.show();
  o.newTab();
  told.away = true;
  o.go('other.example.org');
  assert.equal(o.state.page.state, 'form', 'nothing was to be sent yet');
  o.ask('For work');
  assert.equal(o.state.page.state, 'failed');
  told.away = false;
  o.ask('For work');
  assert.deepEqual([o.state.page.state, asksOf(told).length], ['sending', 1]);
});

test('a new tab has the colour of the Desk until its website is there', async t => {
  const { opens } = await make(t), { webContents, grounds } = await opens();
  webContents.emit('did-navigate', {}, 'about:blank');
  assert.deepEqual(grounds, ['#121821']);
  webContents.emit('did-navigate', {}, 'https://bank.example.net/');
  assert.deepEqual(grounds, ['#121821', '#ffffff']);
});

const search = { id: 'ddg', name: 'Search', url: 'https://html.duckduckgo.com/html/', hosts: ['html.duckduckgo.com'], media: false, upload: true, download: true };
const result = to => 'https://duckduckgo.com/l/?uddg=' + encodeURIComponent(to) + '&rut=1';

test('words open the search page in that tab, and leave no trace elsewhere', async t => {
  const { o, log, told, opens } = await make(t);
  await opens();
  o.show();
  o.setSites([bank, search]);
  o.newTab();
  o.go(' gst  portal ');
  await wait(20);
  const view = views[views.length - 1];
  assert.deepEqual(view.webContents.loaded, ['https://html.duckduckgo.com/html/?q=gst%20portal']);
  assert.equal(o.front, view);
  o.newTab();
  o.go('me@other.example.org');
  assert.equal(o.state.page.wrong, 1);
  o.close(o.state.active);
  assert.ok(!/gst|portal|other/.test(log.join() + JSON.stringify(told) + JSON.stringify(o.state)), JSON.stringify([log, told, o.state]));
});

test('a click on a result goes to its target as any clicked address does', async t => {
  const { o, log, told, opens } = await make(t);
  await opens();
  o.show();
  o.setSites([bank, search]);
  o.newTab();
  o.go('gst portal');
  await wait(20);
  const view = views[views.length - 1], wc = view.webContents;
  wc.at = 'https://html.duckduckgo.com/html/?q=gst%20portal';
  assert.ok(goes(view, result('https://bank.example.net/a?b=1')));
  await wait(20);
  assert.equal(wc.loaded.length, 1, 'not without a click');
  clicks(view);
  assert.ok(goes(view, result('https://bank.example.net/a?b=1')));
  await wait(20);
  assert.equal(wc.loaded[1], 'https://bank.example.net/a?b=1', 'on the list: it opens');
  clicks(view);
  assert.equal(wc.asks({ url: result('https://other.example.org/form?id=7') }).action, 'deny');
  assert.deepEqual([o.state.page.url, o.state.page.state], ['https://other.example.org/form?id=7', 'form']);
  o.ask('For work');
  assert.equal(asksOf(told)[0].from_url, 'https://html.duckduckgo.com/', 'only its host');
  o.askCancel();
  clicks(view);
  assert.ok(goes(view, result('javascript:alert(1)')));
  assert.equal(o.state.page, null);
  assert.equal(goes(view, 'https://html.duckduckgo.com/html/'), false, "the page's own form stays in its host");
  assert.ok(!/gst|example/.test(log.join()), log.join());
});

test('an address of the search page is asked for without its words', async t => {
  const { o, log, told, opens } = await make(t);
  await opens();
  o.show();
  for (const [typed, host] of [['https://html.duckduckgo.com/html/?q=gst%20portal', 'html.duckduckgo.com'], ['duckduckgo.com/gst?q=portal', 'duckduckgo.com'], ['lite.duckduckgo.com./lite/gst', 'lite.duckduckgo.com']]) {
    told.length = 0;
    o.newTab();
    o.go(typed);
    assert.equal(o.state.page.url, `https://${host}/`);
    o.answered(asksOf(told)[0].id, 'unknown');
    o.ask('For work');
    assert.ok(asksOf(told).length > 0 && asksOf(told).every(a => a.url === `https://${host}/`), JSON.stringify(told));
    assert.ok(!/gst|portal/.test(JSON.stringify(told) + log.join()), JSON.stringify(told));
    o.close(o.state.active);
  }
});

test('an address of our own opens in the Desk, and its box goes', async t => {
  const { o, log, told, opens } = await make(t);
  await opens();
  o.show();
  o.setSites([bank, search]);
  told.length = 0;
  o.newTab();
  o.go('https://erp.example.com/app/task/T-1?a=1');
  await wait(20);
  assert.deepEqual(told.filter(x => x.own || x.type === 'ask'), [{ own: 'https://erp.example.com/app/task/T-1?a=1' }]);
  assert.deepEqual([o.state.tabs.map(x => x.id), views.length], [['bank'], 1], 'nothing of it was loaded outside');
  assert.ok(!/erp|task/.test(log.join()), log.join());
});

const post = { ...bank, id: 'post', name: 'Post', url: 'https://post.example.net/', hosts: ['post.example.net'] };
const comes = (view, url) => { view.webContents.at = url; view.webContents.emit('did-navigate', {}, url); };
const tabsOf = told => told.filter(x => x.type === 'tabs').pop().tabs.map(x => x.site);

test('a tab is the site of the page in front, not the one it began with', async t => {
  const { o, told, opens } = await make(t);
  const view = await opens();
  assert.ok(o.setSites([bank, post]));
  comes(view, 'https://bank.example.net/');
  comes(view, 'https://post.example.net/x');
  assert.deepEqual([o.state.tabs.map(x => x.name), tabsOf(told)], [['Post'], ['post']]);
  assert.equal(o.open('bank'), '');
  assert.deepEqual([o.state.tabs.map(x => x.name), new Set(o.state.tabs.map(x => x.id)).size], [['Post', 'Example Bank'], 2], 'the first site opens again beside it');
  assert.equal(o.open('post'), '');
  assert.equal(o.front, view);
  assert.ok(o.setSites([post]));
  assert.deepEqual([o.state.tabs.map(x => x.name), view.webContents.gone], [['Post'], false], 'what began with a removed site stays while its page is listed');
});

test('a website taken off the list goes, also when the tab began with another', async t => {
  const { o, told, opens } = await make(t);
  const view = await opens();
  o.setSites([bank, post]);
  comes(view, 'https://post.example.net/x');
  assert.ok(o.setSites([bank]));
  assert.deepEqual([view.webContents.gone, o.state.tabs, tabsOf(told)], [true, [], []]);
});

test('of a page and the window it opened, only what is off the list goes', async t => {
  const { o, told, opens } = await make(t);
  const first = await opens();
  o.setSites([bank, post]);
  comes(first, 'https://bank.example.net/');
  const wc = first.webContents.asks({ url: 'https://post.example.net/pay' }).createWindow({}), second = views[views.length - 1];
  assert.equal(second.webContents, wc);
  comes(second, 'https://post.example.net/pay');
  assert.deepEqual(tabsOf(told), ['post']);
  o.setSites([bank]);
  assert.deepEqual([second.webContents.gone, first.webContents.gone, o.front === first, tabsOf(told), o.state.tabs[0].name], [true, false, true, ['bank'], 'Example Bank']);
  const blank = first.webContents.asks({ url: 'about:blank' }).createWindow({});
  o.setSites([post]);
  assert.deepEqual([first.webContents.gone, blank.gone, o.state.tabs], [true, true, []], 'an empty window goes with the page that opened it');
});

test('Cancel never goes back to a website that is off the list', async t => {
  const { o, opens } = await make(t);
  const view = await opens();
  o.show();
  o.setSites([bank, post]);
  comes(view, 'https://post.example.net/x');
  clicks(view);
  goes(view, 'https://other.example.org/x');
  assert.equal(o.state.page.back, true);
  o.setSites([bank]);
  assert.deepEqual([view.webContents.gone, o.state.page.kind, o.state.page.back], [true, 'ask', false], 'the question stays, nothing is behind it');
  o.askCancel();
  assert.deepEqual([o.state.tabs, o.front], [[], null]);
});

test('a new window with a command of the server is loaded nowhere, whether the Desk runs or not', () => {
  const { App } = require('../../src/app.js'), erp = 'https://erp.example.com';
  for (const runs of [false, true]) {
    const did = [], it = { config: { sites: [erp], deskOrigin: erp, desk: erp + '/place' }, log: nothing, requests: {}, deskRuns: () => runs, tellDesk: (...x) => did.push(x), lateFile: x => did.push(x), desk: { webContents: { async loadURL(a) { did.push(a); } } } };
    App.prototype.newWindow.call(it, null, null, erp + '/desk/x?%63md=logout', true);
    assert.deepEqual(did, [], String(runs));
    App.prototype.newWindow.call(it, null, null, erp + '/desk/x', true);
    assert.deepEqual(did, [runs ? ['open-link', { path: '/desk/x' }] : erp + '/desk/x']);
  }
});

test('a late answer to the one who left sets no cookie, whatever page came since', async () => {
  const { App } = require('../../src/app.js'), erp = 'https://erp.example.com', any = () => new Proxy(function () {}, { get: (t, k) => k === 'then' ? undefined : t[k] || (t[k] = any()), apply: () => undefined });
  const on = {}, web = new Proxy({}, { get: (t, k) => (...a) => { on[k] = a.at(-1); } }), desk = { webRequest: web, on: nothing, cookies: { on: nothing } }, rest = any();
  const was = engine.session.fromPartition;
  engine.session.fromPartition = name => name === 'wc-pages' ? rest : new Proxy(desk, { get: (t, k) => t[k] || nothing });
  const it = Object.assign(Object.create(App.prototype), { config: { sites: [erp], deskOrigin: erp, desk: erp + '/app', hostNames: ['erp.example.com'] }, configured: true, began: new Map(), leftAt: 0, wipedTo: 0, past: new Set(), cookieAt: new Map(), requests: any(), log: nothing, state: {}, clicks: new Map(),
    useProxy: async () => {}, nameUs: async () => {}, person: async () => ({}), deskRuns: () => false, slots: {}, drop: '.' });
  try { await it.sessions().catch(e => { if (!on.onHeadersReceived) throw e; }); } finally { engine.session.fromPartition = was; }
  const asks = id => on.onBeforeRequest({ id, resourceType: 'xhr', url: erp + '/late' }, nothing), answer = id => { let got; on.onHeadersReceived({ id, responseHeaders: { 'Set-Cookie': ['sid=x'], other: ['1'] } }, a => { got = a; }); return got.responseHeaders ? Object.keys(got.responseHeaders) : 'as it is'; };
  const goes = () => it.goes({ getURL: () => erp + '/login' }, { isMainFrame: true, url: erp + '/app', preventDefault: nothing }, false);
  asks(1);
  await wait(50);      // the clock ticks in steps
  it.leftAt = require('../../src/win.js').up();      // A has left
  assert.deepEqual(answer(1), ['other']);
  goes();
  assert.deepEqual(answer(1), ['other'], 'also when the main page has gone on');
  await wait(50);      // the clock ticks in steps
  asks(2);
  assert.equal(answer(2), 'as it is', 'the next person signs in');
});

test('the last copy is kept only from a page whose person is still in', () => {
  const { App } = require('../../src/app.js'), core = require('../../src/core.js'), line = { title: 'A', detail: 'B' };
  const it = Object.assign(Object.create(App.prototype), { page: 5, undressed: 4, due: null, wiping: null, out: null, offline: new core.OfflineCopy(), config: { deskOrigin: 'https://erp.example.com' }, settling: 0 });
  const kept = more => { it.offline.clear(); const was = { ...it }; Object.assign(it, more); it.deskSaid({ what: 'keepOffline', inbox: [line], tasks: [] }); Object.assign(it, was); return !it.offline.empty; };
  assert.deepEqual([kept({}), kept({ due: { told: false } })], [true, true]);
  assert.deepEqual([kept({ undressed: 5 }), kept({ due: { told: true } }), kept({ wiping: Promise.resolve() }), kept({ out: { at: '' } })], [false, false, false, false]);
});

test('a sign-out waits for the server, and only its answer ends the wait', () => {
  const { App } = require('../../src/app.js'), core = require('../../src/core.js'), erp = 'https://erp.example.com', out = erp + '/api/method/erpnext_drive_integrations.portal.sso.finish_logout';
  const it = Object.assign(Object.create(App.prototype), { due: null, out: null, offline: new core.OfflineCopy(), config: { deskOrigin: erp }, settling: 0 });
  it.offline.keep([{ title: 'A', detail: 'B' }], [], 0);
  for (const other of [erp + '/app', erp + '/api/method/x?y=portal.sso.finish_logout', erp + '/api/method/other.portal.sso.finish_logout', out + '/x', 'https://other.example.net/api/method/a.portal.sso.finish_logout']) { it.goesOut(other); assert.equal(it.out, null, other); }
  it.goesOut(out);
  assert.deepEqual([it.out.at, it.offline.empty], [out, true]);
  for (const [address, status] of [[out, 502], [out, 500], [out, 407], [erp + '/app', 200], [erp + '/login', 0]]) { it.wentOut(address, status); assert.ok(it.out, address + status); }
  it.wentOut(erp + '/login', 200);
  assert.equal(it.out, null);
  it.goesOut(out);
  it.out.reached = true;
  it.wentOut(erp + '/app', 200);
  assert.equal(it.out, null, 'the server itself led to the Desk');
});

test('a sign-out that the server always answers with an error ends, and the wipe runs; no answer never ends it', () => {
  const { App } = require('../../src/app.js'), core = require('../../src/core.js'), erp = 'https://erp.example.com', out = erp + '/api/method/erpnext_drive_integrations.portal.sso.finish_logout';
  const log = [], it = Object.assign(Object.create(App.prototype), { due: { told: true, since: 1, seen: false }, out: null, offline: new core.OfflineCopy(), config: { deskOrigin: erp }, settling: 0, navAt: 1, desk: { webContents: { getURL: () => out } }, log: t => log.push(t), refresh: nothing, state: { retries: 3 } });
  const tries = status => { it.goesOut(out); it.wentOut(out, status); it.loaded(status, out); clearTimeout(it.settling); };
  for (let n = 0; n < 12; n++) for (const status of [502, 503, 504]) tries(status);
  assert.ok(it.out, 'the server was not there');
  for (const status of [500, 501, 500, 502, 505]) tries(status);
  assert.deepEqual([!!it.out, it.out.refusals], [true, 4]);
  it.goesOut(out);
  it.loaded(500, out);
  assert.equal(it.out, null);
  assert.ok(it.settling && !it.settling._destroyed, 'the wipe is on its way');
  assert.deepEqual([it.due.told, it.state.deskFailed, it.state.retries], [true, true, 1], 'and the Desk is tried soon');
  clearTimeout(it.settling);
  assert.equal(log.filter(t => t.startsWith('sign-out: the server answers')).length, 1);
});

test("a page that goes to the sign-out without a word leaves the mark for the next start", t => {
  const { App } = require('../../src/app.js'), core = require('../../src/core.js'), win = require('../../src/win.js'), fs = require('node:fs'), os = require('node:os'), path = require('node:path'), erp = 'https://erp.example.com';
  const data = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-')), at = erp + '/api/method/erpnext_drive_integrations.portal.sso.finish_logout';
  t.after(() => fs.rmSync(data, { recursive: true, force: true }));
  const make = holds => Object.assign(Object.create(App.prototype), { holds, data, due: null, out: null, offline: new core.OfflineCopy(), config: { deskOrigin: erp }, settling: 0, navAt: 1, log: nothing, desk: { webContents: { getURL: () => erp + '/app' } } });
  const nobody = make(false);
  nobody.goesOut(at);
  assert.deepEqual([nobody.due, win.marked(data)], [null, false], 'nobody was in');
  const it = make(true);
  it.goesOut(erp + '/app');
  assert.deepEqual([it.due, win.marked(data)], [null, false]);
  it.goesOut(at);
  assert.deepEqual([it.due.told, win.marked(data), it.out.at], [true, true, at]);
});

test('a sign-out that ended only at the business system goes on at the sign-in service', () => {
  const { App } = require('../../src/app.js'), core = require('../../src/core.js'), erp = 'https://erp.example.com', sso = 'https://login.example.com', out = erp + '/api/method/erpnext_drive_integrations.portal.sso.finish_logout';
  for (const next of [erp + '/outpost.goauthentik.io/sign_out', sso + '/application/o/suite/end-session/']) {
    const it = Object.assign(Object.create(App.prototype), { due: null, out: null, offline: new core.OfflineCopy(), config: { deskOrigin: erp, sign_in_site: sso }, settling: 0 });
    it.ledOut(next);
    assert.equal(it.out, null, 'no sign-out is on its way');
    it.goesOut(out); it.ledOut(next);
    assert.deepEqual(it.out, { at: next, reached: true, refusals: 0 });
    it.ledOut(sso + '/if/flow/ends/');
    assert.equal(it.out.at, next, 'a step of the service is not where to begin');
    it.goesOut(next); it.wentOut(next, 502);
    assert.equal(it.out.at, next);
    it.wentOut(erp + '/login', 200);
    assert.equal(it.out, null);
  }
  for (const other of [erp + '/x/end-session/', sso + '/outpost.goauthentik.io/sign_out', 'https://other.example.net/end-session/']) assert.equal(core.isServiceSignOut({ deskOrigin: erp, sign_in_site: sso }, other), false, other);
});

test('one answer about unsaved work is for one way out, and a sign-out is none', async () => {
  const { App } = require('../../src/app.js'), { up } = require('../../src/win.js');
  let asked = 0, says = true;
  const it = Object.assign(Object.create(App.prototype), { yesAt: -Infinity, leftAt: up(), config: { sites: [], deskOrigin: 'https://erp.example.com' }, deskRuns: () => false, log: nothing, clicks: new Map(), askLeave: () => { asked++; return says; } });
  const may = () => [it.mayLeave(), asked];
  assert.deepEqual(may(), [true, 1], 'just after a sign-out it is asked');
  assert.deepEqual(may(), [true, 1], 'the app in the Desk goes with it');
  it.goes({ getURL: () => '' }, { isMainFrame: true, url: 'https://erp.example.com/app', preventDefault: nothing }, false);
  says = false;
  assert.deepEqual([may(), may()], [[false, 2], [false, 3]], 'a no is asked again');
});

test('back, forward and reload: grey where there is nothing, and a form is never sent again', async t => {
  const { o, opens } = await make(t), { webContents: wc } = await opens(), ways = () => { const { back, forward, loading, reload } = o.state.tabs[0]; return [back, forward, loading, reload]; };
  const all = () => { wc.did.length = 0; for (const what of ['back', 'forward', 'reload', 'constructor']) o.turn('bank', what); return wc.did.join(); };
  wc.past.push('about:blank', 'https://bank.example.net/', 'https://bank.example.net/2', 'https://other.example.org/');
  wc.navigationHistory.now = 1;
  assert.deepEqual([ways(), all()], [[false, true, false, true], 'forward,reload'], 'behind the first page there is only the empty one');
  wc.navigationHistory.now = 2;
  assert.deepEqual([ways(), all()], [[true, false, false, true], 'back,reload'], 'nor to a site that is not on the list');
  wc.busy = true;
  assert.equal(all(), 'back,stop');
  wc.busy = false;
  wc.asked = 'POST';
  wc.emit('did-navigate', {}, 'https://bank.example.net/2');
  assert.deepEqual([ways()[3], all()], [false, 'back']);
  wc.emit('did-navigate', {}, 'https://bank.example.net/2');
  assert.equal(ways()[3], true, 'the next page');
  o.turn('nobody', 'back');
  o.show();
  o.newTab();
  o.turn(o.state.active, 'reload');
  assert.equal(o.state.tabs[1].reload, undefined, 'our own page has none');
});

test('the Desk hears what stands on each tab, and shows one by its id', async t => {
  const { o, told, opens } = await make(t), view = await opens(), last = () => told.filter(x => x.type === 'tabs').pop().tabs;
  view.webContents.getTitle = () => 'what the website says';
  view.webContents.emit('page-title-updated');
  o.setSites([{ ...bank, name: 'Example\u202e\u0007 ' + 'x'.repeat(150) }]);
  o.newTab();
  const [first, second] = last();
  assert.deepEqual([first.id, first.site, first.active, first.current, first.title.length, /^Example x+$/.test(first.title)], ['bank', 'bank', false, false, 80, true]);
  assert.deepEqual([second.title, second.current, second.active], ['New tab', true, true]);
  o.go('other.example.org/secret?x=1');
  assert.equal(last()[1].title, 'other.example.org');
  assert.ok(!/secret|what the/.test(JSON.stringify(told.filter(x => x.type === 'tabs'))));
  o.hide();
  assert.equal(o.tab('nobody'), false);
  assert.deepEqual([o.shown, o.state.active], [false, second.id]);
  assert.equal(o.tab('bank'), true);
  assert.deepEqual([o.shown, last()[0].current], [true, true]);
});

test('a page that got the microphone or the camera may be in a call, until it is left', async t => {
  const { o, opens } = await make(t);
  let asks;
  const { webContents: wc, session } = await opens(), may = (permission, mediaTypes) => { asks(wc, permission, () => {}, { requestingUrl: bank.url, mediaTypes }); return o.captures; };
  asks = session.asks;
  assert.equal(may('media', ['audio']), false, 'not for this site');
  o.setSites([{ ...bank, media: true }]);
  assert.deepEqual([may('fullscreen'), may('media', []), may('media', ['audio'])], [false, false, true]);
  o.newTab();
  assert.equal(o.captures, true, 'in a tab behind too');
  wc.emit('did-navigate', {}, bank.url);
  assert.equal(o.captures, false);
  may('media', ['video']);
  o.close('bank');
  assert.equal(o.captures, false);
});
