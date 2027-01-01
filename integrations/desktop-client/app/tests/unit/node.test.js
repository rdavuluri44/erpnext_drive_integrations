// The node's process, with a small stand-in of our own.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const crypto = require('node:crypto');
const { spawnSync } = require('node:child_process');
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

test('the updater says yes or no, or nothing', async () => {
  const ask = (script, limit = 60000) => new Promise(done => win.askToSwitch(process.execPath, ['-e', script], limit, () => done('yes'), code => done(code)));
  const yes = 'process.stdout.write(JSON.stringify({ result: "yes" }) + "\\n");';
  assert.equal(await ask(`if (process.env.WC_UPDATE_ANSWER === '1') ${yes} setTimeout(() => {}, 1500)`), 'yes');
  assert.equal(await ask(`process.stdout.write('{"resu'); setTimeout(() => process.stdout.write('lt":"yes"}\\n'), 300); setTimeout(() => {}, 1500)`), 'yes');
  assert.equal(await ask('process.stdout.write(JSON.stringify({ result: "failed", code: "file_in_use" }) + "\\n"); process.exitCode = 13'), 13);
  assert.equal(await ask('process.stdout.write(JSON.stringify({ result: "yes, but" }) + "\\n"); process.exitCode = 1'), 1);
  assert.equal(await ask('setTimeout(() => {}, 60000)', 1000), -1);
  // What the other program has done, its files say: no fixed times, for a build machine may stand still for seconds.
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-')), file = name => path.join(folder, name);
  const until = async what => { for (const end = Date.now() + 60000; !what() && Date.now() < end;) await new Promise(done => setTimeout(done, 50)); return what(); };
  // The PC sleeps, or we stand still, past the limit: the yes that lies there counts.
  assert.equal(await new Promise(done => {
    win.askToSwitch(process.execPath, ['-e', `const fs = require('fs'); fs.writeSync(1, '{"result":"yes"}\\n'); fs.writeFileSync(process.argv[1], 'x'); setTimeout(() => {}, 3000)`, file('said')], 1000, () => done('yes'), done);
    for (const from = Date.now(); Date.now() < from + 1500 || (!fs.existsSync(file('said')) && Date.now() < from + 60000);); // nothing of ours runs meanwhile
  }), 'yes');
  // Ended by us: it does not go on, and we hear nothing of it. It would go on as soon as it may, which is after our stop.
  let heard = '';
  const stop = win.askToSwitch(process.execPath, ['-e', `const fs = require('fs'), [, pid, may, went] = process.argv; fs.writeFileSync(pid, process.pid + '\\n');
    setInterval(() => { if (fs.existsSync(may)) { fs.writeFileSync(went, 'x'); fs.writeSync(1, '{"result":"yes"}\\n'); process.exit(); } }, 20)`, file('pid'), file('may'), file('went')], 120000, () => { heard = 'yes'; }, code => { heard = code; });
  const pid = () => { try { return Number(/^(\d+)\n$/.exec(fs.readFileSync(file('pid'), 'utf8'))[1]); } catch { return 0; } };
  assert.ok(await until(pid), 'it runs');
  stop();
  fs.writeFileSync(file('may'), 'x');
  assert.ok(await until(() => { try { process.kill(pid(), 0); return false; } catch { return true; } }), 'it has ended');
  await new Promise(done => setTimeout(done, 200));      // room for a word that must not come
  assert.deepEqual([heard, fs.existsSync(file('went'))], ['', false]);
  assert.equal(await new Promise(done => win.askToSwitch(path.join(__dirname, 'no-such-program'), [], 5000, () => done('yes'), done)), -1);
});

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

test('every start says once which version runs with which settings, by the checksum of the file\'s bytes', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-unit-')), log = path.join(root, 'data', 'app.log');
  const example = fs.readFileSync(path.join(__dirname, '../../config.example.json'));
  // From outside, by sha256sum: of nothing, and of "{}".
  const known = [['', 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855'], ['{}', '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a']];
  const starts = (version, bytes, ...args) => {
    const folder = path.join(root, 'versions', version), file = path.join(folder, 'config.json');
    fs.mkdirSync(folder, { recursive: true });
    fs.rmSync(log, { force: true });
    if (bytes === null) fs.rmSync(file, { force: true }); else fs.writeFileSync(file, bytes);
    const p = spawnSync(process.execPath, [path.join(__dirname, 'main-standin.js'), folder, ...args], { encoding: 'utf8' });
    const lines = fs.readFileSync(log, 'utf8').split('\r\n').filter(Boolean).map(l => l.slice(20));
    return { code: p.status, wrong: p.stderr, start: lines.filter(l => l.startsWith('start: ')), said: lines.filter(l => l.startsWith('this system: ')) };
  };
  const sum = bytes => crypto.createHash('sha256').update(bytes).digest('hex'), changed = Buffer.concat([example, Buffer.from('\n')]);
  for (const [version, bytes, want] of [['1.2.3', example, sum(example)], ['1.2.4', example, sum(example)], ['1.2.4', changed, sum(changed)], ['1.2.4', null, 'missing'], ...known.map(([text, is]) => ['1.2.4', text, is]),
    ...[Buffer.concat([Buffer.from([0xef, 0xbb, 0xbf]), example]), Buffer.from([0xff, 0xfe, 0x00, 0x80]), Buffer.alloc((1 << 20) + 1, 32)].map(b => ['1.2.4', b, sum(b)])]) {
    const got = starts(version, bytes);
    assert.deepEqual([got.code, got.said], [0, [`this system: ${version}, settings ${want}`]], got.wrong);
    assert.equal(got.start.length, 1);
    assert.equal(got.start[0].split(',')[0], `start: ${version}`);
  }
  assert.deepEqual(starts('1.2.4', example).start, ['start: 1.2.4']);      // the example's settings are good ones
  const refused = starts('1.2.4', example, '--no-sandbox');      // it ends before it starts
  assert.deepEqual([refused.code, refused.said, refused.start.length], [4, [], 1]);
  fs.rmSync(root, { recursive: true });
});

test('signs a fault report by its digest; nothing when the node cannot, is silent or has ended', async () => {
  const { node, next } = start('good'), sha = 'ab'.repeat(32);
  assert.equal(await node.signFault(sha), null);
  node.start();
  await next(); await next(); await next();
  assert.deepEqual(await node.signFault(sha), { signature: sha + sha, machine_key: 'a'.repeat(32) });
  assert.equal(await node.signFault('none'), null);
  const silent = node.signFault('silent');
  await node.stop();
  assert.equal(await silent, null);
});

test('a start that fails: the box names a full disk and nothing else', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'wc-unit-')), folder = path.join(root, 'versions', '1.2.3');
  fs.mkdirSync(folder, { recursive: true });
  const box = (at, as) => { const p = spawnSync(process.execPath, [path.join(__dirname, 'main-standin.js'), folder], { encoding: 'utf8', env: { ...process.env, WC_FAILS: at, FAILS_AS: as } }); return [p.status, p.stdout]; };
  const other = 'The program could not start. Restart the PC. If it happens again, ask your administrator.';
  for (const at of ['folder', 'ready']) {
    assert.deepEqual(box(at, 'ENOSPC'), [3, 'The disk is full. Free some space.']);
    assert.deepEqual(box(at, 'EPERM'), [3, other]);
  }
  fs.rmSync(root, { recursive: true });
});
