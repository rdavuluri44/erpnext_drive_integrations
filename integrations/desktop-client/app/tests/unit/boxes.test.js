'use strict';
// The boxes of Windows over our window (src/boxes.js), with a stand-in for the engine: no window. Written with AI assistance (Claude).
const test = require('node:test'), assert = require('node:assert');
const Module = require('node:module'), { EventEmitter } = require('node:events');

let shown = [], passed = 0, enabled = true, away = false, back = 0;
const window_ = { isDestroyed: () => false, isEnabled: () => enabled, isMinimized: () => away, restore() { away = false; back++; }, getBounds: () => ({ x: 0, y: 0 }) };
class BaseWindow { show() {} destroy() { passed++; } }
const dialog = { showMessageBox: (w, o) => { enabled = false; return new Promise(done => { const end = response => { enabled = true; done({ response }); }; shown.push({ w, o, end }); o.signal.addEventListener('abort', () => end(o.cancelId)); }); } };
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
