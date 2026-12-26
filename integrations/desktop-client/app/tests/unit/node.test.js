// The node's process, with a small stand-in of our own.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { Node } = require('../../src/node.js');
const win = require('../../src/win.js');

const CONFIG = { control_url: 'https://net.example.com', hosts: [], support_admins: [], call_server: '100.64.0.9:3478' };
function start(how, config = CONFIG) {
  const heard = [], waiting = [];
  const put = x => { const w = waiting.shift(); if (w) w(x); else heard.push(x); };
  const next = () => new Promise(done => (heard.length ? done(heard.shift()) : waiting.push(done)));
  const node = new Node({ config, program: process.execPath, args: [path.join(__dirname, 'node-standin.js'), how], stateDir: 'C:\\s', deviceName: 'PC', downloadsDir: 'C:\\d',
    events: { ports: p => put(['ports', p]), says: s => put(['says', s]), ended: s => put(['ended', s]), log: t => put(['log', t]) } });
  return { node, next, heard };
}

test('starts it, reads its lines, tells it a sign-out, ends it', async () => {
  process.env.GODEBUG = 'x';
  const { node, next, heard } = start('good');
  node.start();
  delete process.env.GODEBUG;
  const [what, ports] = await next();
  assert.equal(what, 'ports');
  assert.deepEqual([ports.proxy, ports.helper, ports.calls, ports.password.length, ports.token.length], [51234, 51235, 51236, 64, 64]);
  assert.ok(ports.password !== ports.token);
  assert.deepEqual(await next(), ['says', { t: 'state', state: 'connected', code: '' }]);
  assert.deepEqual(await next(), ['says', { t: 'state', state: 'failed', code: '12 PC 64 clean 3' }]);
  const password = node.signedOut();
  assert.ok(password.length === 64 && password !== ports.callPassword);
  assert.equal((await next())[1].code, 'signed_out 64');
  await node.stop();
  assert.deepEqual(heard, [['ports', null]]);      // ended by us: nothing to start again
});

test('one that ends by itself: its ports go at once, and it is started again later and later', async () => {
  const { node, next } = start('dies');
  for (const seconds of [1, 2, 5]) {
    node.start();
    assert.deepEqual([await next(), await next(), await next()], [['ports', null], ['log', 'node: ended by itself'], ['ended', seconds]]);
  }
  const none = start('good');
  none.node.program = 'C:\\no\\such.exe';
  none.node.start();
  assert.equal((await none.next())[1], 'node: did not start');
});

test('one that does not end is ended', async () => {
  const { node, next } = start('stays', { ...CONFIG, call_server: '' });
  node.start();
  await next();
  assert.equal(node.signedOut(), '');
  const at = Date.now();
  await node.stop();
  assert.ok(Date.now() - at > 2500 && Date.now() - at < 6000);
});

test('files and the log', () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-unit-')), file = path.join(folder, 'a.txt');
  assert.ok(win.writeWhole(file, 'a,b') && win.readWhole(file, 100) === 'a,b' && win.readWhole(file, 2) === null && win.readWhole(file + 'x', 9) === null && !win.writeWhole(path.join(folder, 'no', 'a'), 'x'));
  const log = new win.Log(folder);
  log.write('one\r\ntwo');
  assert.match(fs.readFileSync(log.file, 'utf8'), /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d one {2}two\r\n$/);
  fs.writeFileSync(log.file, 'x'.repeat(win.Log.MOST + 1));
  log.write('new');
  assert.ok(fs.statSync(log.file).size < 100 && fs.existsSync(log.file + '.1'));
  fs.rmSync(folder, { recursive: true });
});
