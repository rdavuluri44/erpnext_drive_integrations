// window.desktopClient as the Desk's page gets it: the real src/preload-desk.js, with a stand-in for Electron.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function desk() {
  const sent = [], heard = {};
  class RTC { setConfiguration() {} getConfiguration() {} get signalingState() { return ''; } }
  class Look { observe() {} unobserve() {} }
  const page = { Blob, performance, setTimeout, URL, atob, console, process: { argv: ['--wc=' + btoa(JSON.stringify({ desk: 'https://erp.example.com', chat: '', version: '1.2.3' }))], isMainFrame: true },
    HTMLVideoElement: class {}, Document: class {}, RTCPeerConnection: RTC, ResizeObserver: Look, addEventListener() {}, setInterval() {}, origin: 'https://erp.example.com',
    document: { hasFocus: () => true, getElementById: () => null, querySelector: () => null }, open() {} };
  page.window = page.self = page.top = page;
  page.require = name => {
    assert.equal(name, 'electron');
    return { contextBridge: { executeInMainWorld: ({ func, args }) => func(...args) }, ipcRenderer: { send: (...x) => sent.push(x), sendSync: () => false, on: (name, fn) => { heard[name] = fn; } } };
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../../src/preload-desk.js'), 'utf8'), page);
  const settle = () => new Promise(done => setTimeout(done, 20));
  return { api: page.desktopClient, sent, tell: (name, value, bytes) => heard.wc(null, name, JSON.stringify(value), bytes), settle };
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
