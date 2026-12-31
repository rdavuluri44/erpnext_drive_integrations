'use strict';
// The boxes of Windows over our window (src/boxes.js), with a stand-in for the engine: no window. Written with AI assistance (Claude).
const test = require('node:test'), assert = require('node:assert');
const Module = require('node:module'), { EventEmitter } = require('node:events');

let shown = [], passed = 0, enabled = true, away = false, back = 0, asked = 0;
const window_ = { isDestroyed: () => false, isEnabled: () => enabled, isMinimized: () => away, restore() { away = false; back++; }, getBounds: () => ({ x: 0, y: 0 }), isVisible: () => true, focus() { asked++; } };
class BaseWindow { show() {} destroy() { passed++; } }
const dialog = { showMessageBox: (w, o) => { enabled = false; return new Promise(done => { const end = (response, checkboxChecked) => { enabled = true; done({ response, checkboxChecked }); }; shown.push({ w, o, end }); o.signal.addEventListener('abort', () => end(o.cancelId)); }); } };
const load = Module._load;
Module._load = function (name, ...more) { return name === 'electron' ? { BaseWindow, dialog } : load.call(this, name, ...more); };
const { Boxes } = require('../../src/boxes.js');
Boxes.LOOK = 5;
const wait = ms => new Promise(done => setTimeout(done, ms));

function make() {
  shown = []; passed = back = 0; enabled = true; away = false;
  const log = [], said = [], boxes = new Boxes({ window: () => window_, log: t => log.push(t) }), wc = Object.assign(new EventEmitter(), { isDestroyed: () => false });
  wc.on('-run-dialog', () => said.push('the engine'));
  boxes.watch(wc, frame => frame);
  const asks = (frame, dialogType = 'confirm') => wc.emit('-run-dialog', { frame, dialogType, messageText: 'Text of a page' }, (yes, text) => said.push([frame, yes, text]));
  return { log, said, boxes, wc, asks };
}

test('one box at a time, each owned by our window; the log says whose it is and nothing of its text', async () => {
  const { log, said, boxes, asks } = make();
  asks('Desk'); asks('embedded page'); asks('local page', 'alert');
  await wait(20);
  assert.deepEqual([shown.length, log, boxes.shown], [1, ['box: open, Desk'], true]);
  assert.deepEqual([shown[0].w === window_, shown[0].o.message, shown[0].o.buttons, shown[0].o.cancelId], [true, 'Text of a page', ['OK', 'Cancel'], 1]);
  shown[0].end(0); await wait(20);
  shown[1].end(1); await wait(20);
  assert.deepEqual(shown[2].o.buttons, ['OK']);
  shown[2].end(0); await wait(20);
  assert.deepEqual(said, [['Desk', true, ''], ['embedded page', false, ''], ['local page', true, '']], "and not the engine's own box");
  assert.deepEqual([log, boxes.shown], [['box: open, Desk', 'box: open, embedded page', 'box: open, local page'], false]);
});

test('a box waits for a file window; a prompt is a no, as the engine has it', async () => {
  const { said, asks } = make();
  enabled = false;      // a file window is open
  asks('Desk'); asks('Desk', 'prompt');
  await wait(20);
  assert.deepEqual([shown.length, said], [0, [['Desk', false, '']]]);
  enabled = true;
  await wait(20);
  assert.equal(shown.length, 1);
  shown[0].end(0); await wait(10);
});

test("the engine's tick against more boxes: only for the page that asks for it, from its second box on, for each address", async () => {
  const { said, boxes, asks: plain } = make(), wc = Object.assign(new EventEmitter(), { isDestroyed: () => false });
  boxes.watch(wc, () => 'embedded page', true);
  const asks = (origin, id) => wc.emit('-run-dialog', { frame: { origin, url: origin + '/x' }, dialogType: 'confirm', messageText: id }, yes => said.push([id, yes]));
  const ends = async (...with_) => { const at = shown.length - 1; shown[at].end(...with_); await wait(20); };
  asks('https://a.example.net', 1); await wait(20);
  assert.equal(shown[0].o.checkboxLabel, ''); await ends(0);
  asks('https://a.example.net', 2); asks('https://a.example.net', 3); await wait(20);
  assert.equal(shown[1].o.checkboxLabel, 'Prevent this app from creating additional dialogs');
  await ends(0, true);
  assert.deepEqual([shown.length, said], [2, [[1, true], [2, true], [3, false]]], 'the one that waited is not shown any more');
  asks('https://a.example.net', 4); await wait(20);
  assert.deepEqual([shown.length, said.at(-1)], [2, [4, false]]);
  asks('https://b.example.net', 5); await wait(20);
  assert.deepEqual([shown.length, shown[2].o.checkboxLabel], [3, '']); await ends(1);
  for (const n of [3, 4]) { plain('Desk'); await wait(20); assert.equal(shown[n].o.checkboxLabel, '', 'our own pages have none, as before'); await ends(0, false); }
});

test('a page that has gone takes its boxes with it, the ones that wait too', async () => {
  const { said, wc, asks, boxes } = make();
  asks('Desk'); asks('embedded page');
  await wait(20);
  wc.emit('-cancel-dialogs');
  await wait(30);
  assert.deepEqual([shown.length, said, boxes.open], [1, [], false]);
  asks('Desk');
  await wait(20);
  assert.equal(shown.length, 2, 'the next page asks as before');
  shown[1].end(0); await wait(10);
});

test("a person's own act: our window asks for the front before the box is brought, once for what comes together; a page's act asks for nothing", () => {
  const { boxes } = make(), at = asked;
  boxes.bring();
  assert.deepEqual([asked - at, passed], [0, 0], 'without a box the window itself is brought (app.js)');
  enabled = false;
  boxes.bring(); boxes.bring();
  assert.deepEqual([asked - at, passed], [1, 1], 'a second wish at once would take the front from the box again');
  const page = make().boxes;
  enabled = false;
  page.front();
  assert.deepEqual([asked - at, passed], [1, 1]);
  const small = make().boxes;
  enabled = false; away = true;
  small.bring();
  assert.deepEqual([asked - at, passed, back], [1, 0, 1], 'a window that was put away comes back with its box');
  enabled = true;
});

test('the open box is brought to the front; without one nothing happens', () => {
  const { boxes } = make();
  boxes.front();
  assert.equal(passed, 0);
  enabled = false;
  boxes.front(); boxes.front();
  assert.equal(passed, 1, 'once for what comes together');
  away = true;
  boxes.front();
  assert.deepEqual([passed, back], [1, 0], 'just brought');
});

test('a box has closed: our window asks for the front only when the box gave it to us, and not over the next box or when it was put away', async () => {
  const { boxes } = make();
  const closes = async (yes, before, then = () => {}) => { asked = 0; enabled = false; boxes.activated(yes, before); enabled = true; then(); boxes.closed(); await wait(5); const n = asked; enabled = true; away = false; return n; };
  assert.equal(await closes(true, true), 2);
  assert.equal(await closes(false, true), 0, 'the front went to the box');
  assert.equal(await closes(true, false), 0, 'a person came from another program');
  asked = 0; boxes.closed(); await wait(5);
  assert.equal(asked, 0, 'closed while another program had the front; and one sign is for one box');
  asked = 0; boxes.activated(true, true); boxes.closed(); await wait(5);
  assert.equal(asked, 0, 'no box was open');
  assert.equal(await closes(true, true, () => { away = true; }), 0);
  enabled = false; boxes.activated(true, true); enabled = true; asked = 0; boxes.closed(); enabled = false; await wait(5);
  assert.equal(asked, 1, 'the next box came at once: it keeps the front'); enabled = true;
});
