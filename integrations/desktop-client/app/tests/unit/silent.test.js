'use strict';
// The box about a Desk that does not answer (src/silent.js), and what "Load again" does in src/app.js. No window. Written with AI assistance (Claude).
const test = require('node:test'), assert = require('node:assert'), { EventEmitter } = require('node:events');
const Module = require('node:module'), load = Module._load;
Module._load = function (name, ...more) { return name === 'electron' ? {} : load.call(this, name, ...more); };
const fs = require('node:fs'), path = require('node:path'), { Silent } = require('../../src/silent.js'), { App } = require('../../src/app.js'), { eventOf } = require('../../src/faults.js');
const wait = ms => new Promise(done => setTimeout(done, ms));
test('the texts are the agreed ones, and the time is 6 seconds', () => {
  const said = fs.readFileSync(path.join(__dirname, '../../pages/silent.html'), 'utf8').split('<main')[1].split('</main>')[0].replace(/^[^>]*>/, '').replace(/<[^>]*>/g, '|').split(/[|\n]+/).filter(Boolean);
  assert.deepEqual(said, ["The Desk isn't answering.", "What isn't saved will be lost.", 'Wait', 'Load again']);
  assert.equal(Silent.AFTER, 6000);
  Object.assign(Silent, { AFTER: 60, LATE: 400 });      // from here on
});

function make() {
  const it = { boxes: [], log: [], loads: 0, there: true, may: true, held: false, ahead: 0 };
  it.silent = new Silent({ there: () => it.there, may: () => it.may, held: () => it.held, load: () => it.loads++, log: t => it.log.push(t), now: () => performance.now() + it.ahead,
    box: signal => new Promise(done => { const b = { done, open: true }; signal.addEventListener('abort', () => { b.open = false; done(false); }); it.boxes.push(b); }) });
  it.press = () => it.silent.pressed('app-next');
  return it;
}

test('each press has an id of its own, as the contract has it; a Desk that answers in time shows nothing', async () => {
  const it = make(), ids = [it.press(), it.press(), it.silent.pressed('app-previous')];
  assert.equal(new Set(ids).size, 3);
  for (const id of ids) assert.match(id, /^[A-Za-z0-9-]{1,64}$/);
  await wait(20); it.silent.taken(ids[0]); await wait(100);
  assert.deepEqual([it.boxes.length, it.log, it.loads], [0, [], 0]);
});

test('one single press without an answer brings the box; more presses bring no other; the answer takes it away and loads nothing', async () => {
  const it = make(), id = it.press();
  await wait(40); it.press(); it.press(); await wait(50);
  assert.deepEqual([it.boxes.length, it.silent.shown], [1, true], '6 seconds after the first of them');
  it.press(); for (const no of ['k999', 'k0', 'k', '', 'x1', '1']) it.silent.taken(no);
  assert.deepEqual([it.boxes.length, it.boxes[0].open], [1, true], 'an id that nobody waits for');
  it.silent.taken(id); await wait(80);
  assert.deepEqual([it.boxes.length, it.boxes[0].open, it.silent.shown, it.loads], [1, false, false, 0]);
  assert.deepEqual(it.log.map(t => eventOf(t).e), ['page_slow', 'page_answers']);
});

test('a key held down: 200 repeats, then all answers at once, or only the last of them: no box, and an open one goes', async () => {
  for (const heard of [ids => ids, ids => ids.slice(-1), ids => ids.slice(70)]) for (const late of [false, true]) {
    const it = make(), ids = Array.from({ length: 200 }, it.press);
    await wait(late ? 90 : 20);
    assert.equal(it.boxes.length, late ? 1 : 0);
    for (const id of heard(ids)) it.silent.taken(id);
    await wait(90);
    assert.deepEqual([it.boxes.length, it.silent.shown, it.silent.waits, it.loads], [late ? 1 : 0, false, false, 0]);
  }
  const it = make();
  it.press(); it.silent.taken(it.silent.pressed('app-previous')); await wait(90);
  assert.equal(it.boxes.length, 0, 'also the answer to one with Shift after it');
});

test('the open box takes no key for its first second, and never one that is held down or has Ctrl, Alt or Win', () => {
  const key = (key, more) => ({ type: 'keyDown', key, isAutoRepeat: false, control: false, alt: false, meta: false, shift: false, ...more });
  for (const k of ['Enter', ' ', 'Tab', 'Escape', 'a']) assert.deepEqual([0, 999, 1000, 5000].map(ms => Silent.takes(key(k), ms)), [false, false, true, true], k);
  assert.equal(Silent.takes(key('Tab', { shift: true }), 1000), true);
  for (const more of [{ isAutoRepeat: true }, { control: true }, { alt: true }, { meta: true }]) assert.equal(Silent.takes(key('Enter', more), 5000), false);
  assert.equal(Silent.takes(key('Enter'), -Infinity), false, 'not in sight yet');
});

test('"Load again" counts only once the box has been there for a second, "Wait" at once', () => {
  assert.deepEqual([-Infinity, 0, 500, 999, 1000, 1200].map(ms => Silent.chose('load_again', ms)), [null, null, null, null, true, true]);
  assert.deepEqual([-Infinity, 200, 1200].map(ms => Silent.chose('wait', ms)), [false, false, false]);
});

test('with Shift the key has an id and brings no box', async () => {
  const it = make();
  it.silent.pressed('app-previous'); await wait(90);
  assert.equal(it.boxes.length, 0);
});

test('"Wait" closes it; the late answer to the first key does not end the wait of the next', async () => {
  const it = make(), first = it.press();
  await wait(90);
  it.boxes[0].done(false); await wait(90);
  assert.deepEqual([it.boxes.length, it.loads, it.silent.shown], [1, 0, false], 'it does not come by itself');
  it.press(); await wait(20);
  it.silent.taken(first); await wait(80);
  assert.equal(it.boxes.length, 2);
  it.boxes[1].done(true); await wait(10);
  assert.deepEqual([it.loads, it.silent.shown], [1, false]);
});

test('an answer in the same moment as "Load again": nothing is loaded', async () => {
  const it = make(), id = it.press();
  await wait(90);
  it.silent.taken(id); it.boxes[0].done(true); await wait(10);
  assert.equal(it.loads, 0);
});

test('no box where nobody sees it or something of ours is in front; and none after the page has gone', async () => {
  let it = make();
  it.press(); it.may = false; await wait(90);
  it.may = true; await wait(90);
  assert.equal(it.boxes.length, 0, 'it does not come later either');
  for (const gone of [x => { x.there = false; x.silent.look(); }, x => x.silent.clear()]) {
    it = make();
    it.press(); await wait(10); gone(it); await wait(90);
    assert.equal(it.boxes.length, 0);
    it = make();
    it.press(); await wait(90); gone(it); await wait(10);
    assert.deepEqual([it.boxes[0].open, it.silent.shown, it.loads], [false, false, 0]);
  }
  it = make();
  it.press(); it.silent.look(); await wait(90);
  assert.equal(it.boxes.length, 1, 'the Desk is still in front');
  it.silent.clear();
});

test('another box is open at the sixth second: ours waits for its end, and begins anew', async () => {
  const it = make(), id = it.press();
  it.held = true; await wait(150);
  assert.deepEqual([it.boxes.length, it.silent.waits], [0, true]);
  it.held = false; it.silent.freed(); await wait(40);
  assert.equal(it.boxes.length, 0);
  await wait(50);
  assert.equal(it.boxes.length, 1);
  it.silent.taken(id);
  const other = make(), key = other.press();
  other.held = true; await wait(90);
  other.silent.taken(key); other.held = false; other.silent.freed(); await wait(90);
  assert.equal(other.boxes.length, 0, 'answered meanwhile');
});

test('another box of Windows stopped the page, or the PC slept: the time begins anew', async () => {
  let it = make();
  it.press(); await wait(40); it.silent.freed(); await wait(40);
  assert.equal(it.boxes.length, 0);
  await wait(50);
  assert.equal(it.boxes.length, 1);
  it.silent.freed(); assert.equal(it.silent.shown, true); it.silent.clear();
  it = make();
  it.press(); await wait(20); it.ahead = 5000; await wait(70);
  assert.equal(it.boxes.length, 0);
  await wait(60);
  assert.equal(it.boxes.length, 1);
  it.silent.clear();
});

function app() {
  const did = [], wc = Object.assign(new EventEmitter(), { isDestroyed: () => false, isCrashed: () => false, forcefullyCrashRenderer() { did.push('ended'); } });
  const it = Object.assign(Object.create(App.prototype), { desk: { webContents: wc }, again: false, empties: false, state: { deskLoaded: true, deskReady: true }, log: t => did.push(eventOf(t).e), loadDesk: () => did.push('loads'), refresh: () => did.push('refresh') });
  return { it, wc, did };
}

test('"Load again" ends the process of the page that hangs, then loads the Desk once; that is no crash to report', async () => {
  const { it, wc, did } = app();
  it.loadAgain(); it.loadAgain();
  assert.deepEqual([did, it.partOf(wc)], [['page_loaded', 'ended'], '']);
  wc.emit('render-process-gone');
  assert.equal(it.partOf(wc), '', 'whoever hears of it after us');
  await wait(20);
  assert.deepEqual([did, it.again, it.state.deskReady, it.state.deskLoaded, it.partOf(wc)], [['page_loaded', 'ended', 'loads', 'refresh'], false, false, false, 'desk']);
});

test('"Load again" when the page has crashed meanwhile, when the engine says nothing, and when the program stops', async () => {
  let { it, wc, did } = app();
  wc.isCrashed = () => true;
  it.loadAgain();
  assert.deepEqual(did, ['page_loaded', 'loads', 'refresh']);
  ({ it, wc, did } = app());
  it.loadAgain();
  await wait(2200);
  assert.deepEqual(did, ['page_loaded', 'ended', 'loads', 'refresh']);
  wc.emit('render-process-gone'); await wait(20);
  assert.equal(did.length, 4, 'once');
  for (const why of ['ending', 'paused', 'tooOld']) { ({ it, did } = app()); it.state[why] = true; it.loadAgain(); assert.deepEqual(did, [], why); }
});

test('what the Desk gets for a key: with an id only when its page answers it, and only for the applications', () => {
  const asks = (word, more = {}) => {
    const sent = [], started = [];
    App.prototype.deskKey.call({ slots: {}, state: { takesKeys: true }, deskInFront: () => true, deskRuns: () => true, switching: { begins() {} }, hold: { start: () => more.held || 0, box: false }, inTurn: go => go(), loadDesk() {}, regain() {}, desk: { webContents: { focus() {} } },
      tellDesk: (...x) => sent.push(x), silent: { pressed: w => { started.push(w); return 'k1'; } }, ...more }, word, more.from || 'desk');
    return [started, ...sent];
  };
  const held = n => ({ hold: { start: () => n, box: false } });
  assert.deepEqual(asks('app-next'), [['app-next'], ['key', { key: 'app-next', id: 'k1' }]]);
  assert.deepEqual(asks('app-previous', { from: 'web' }), [['app-previous'], ['key', { key: 'app-previous', id: 'k1' }]]);
  assert.deepEqual(asks('app-next', held(4)), [['app-next'], ['hold', { n: '4', box: false, key: 'app-next', id: 'k1' }]]);
  for (const w of ['tab-next', 'tab-previous', 'commands', 'home']) assert.deepEqual(asks(w), [[], ['key', w]]);
  assert.deepEqual(asks('app-next', { state: { takesKeys: false } }), [[], ['key', 'app-next']], 'an older Desk: as before, and never the box');
  assert.deepEqual(asks('app-next', { state: { takesKeys: false }, ...held(4) }), [[], ['hold', { n: '4', box: false, key: 'app-next' }]]);
  for (const no of [{ deskRuns: () => false }, { deskInFront: () => false }]) assert.deepEqual(asks('app-next', no), [[]], 'the sign-in page, and a page of ours in front');
});
