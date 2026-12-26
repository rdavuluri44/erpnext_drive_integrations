// Outside websites: the list, what is never allowed, and the filter, tried with real connections on 127.0.0.1.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const net = require('node:net');
const w = require('../../src/web.js');

const NEVER = JSON.stringify({ version: 1, hosts: { mail: ['mail.example.com', 'mailer.example'], transfer: ['send.example'], storage: [], social: [] } });
const site = (id, more) => ({ id, name: id, url: `https://${id}.example.com/`, hosts: [`${id}.example.com`], ...more });

test("the repository's own list of what is never allowed reads", () => {
  const all = w.readNever(require('node:fs').readFileSync(require('node:path').join(__dirname, '../../../../../erpnext_drive_integrations/thinclient_sessions/web_never.json'), 'utf8'));
  assert.ok(all && all.length > 100, 'every group, every host in its form');
});

test('the list of what is never allowed is read exactly, or nothing opens', () => {
  assert.deepEqual(w.readNever(NEVER), ['mail.example.com', 'mailer.example', 'send.example']);
  for (const bad of ['', '{}', '{"version":2,"hosts":{"mail":[],"transfer":[],"storage":[],"social":[]}}', '{"version":1,"hosts":{"mail":[]}}', '{"version":1,"hosts":{"mail":["A B"],"transfer":[],"storage":[],"social":[]}}',
    '{"version":1,"hosts":{"mail":"x.example","transfer":[],"storage":[],"social":[]}}', '{"version":1,"hosts":{"mail":[],"transfer":[],"storage":[],"social":[],"more":[]}}']) assert.equal(w.readNever(bad), null, bad);
  const s = new w.Sites(null);
  s.set([site('a')]);
  assert.equal(s.ofHost('a.example.com'), null);
});

test('the list of sites is taken whole or not at all', () => {
  assert.deepEqual(w.readSites([site('a', { upload: true, media: 'yes' })]), [{ ...site('a'), media: false, upload: true, download: false }]);      // only a real yes is one
  for (const bad of [{}, [null], [site('a'), site('a')], [site('a', { id: '../x' })], [site('a', { name: '' })], [site('a', { hosts: [] })], [site('a', { hosts: ['*.example.com'] })], [site('a', { hosts: ['127.0.0.1'] })],
    [site('a', { hosts: ['localhost'] })], [site('a', { url: 'http://a.example.com/' })], [site('a', { url: 'https://a.example.com:8443/' })], [site('a', { url: 'https://b.example.com/' })], [site('a', { url: 'https://u@a.example.com/' })],
    [site('a', { hosts: Array.from({ length: 21 }, (_, i) => `h${i}.example.com`) })], Array.from({ length: 101 }, (_, i) => site('s' + i)),
    Array.from({ length: 21 }, (_, i) => site('s' + i, { hosts: [`s${i}.example.com`, ...Array.from({ length: 19 }, (_, k) => `h${k}.s${i}.example`)] }))]) assert.equal(w.readSites(bad), null, JSON.stringify(bad).slice(0, 90));
  const s = new w.Sites([]);
  assert.ok(s.set([site('a')]) && !s.set([{}]) && s.get('a') && !s.get('b'));      // a wrong list leaves the one before
});

test('which host belongs to which site', () => {
  const s = new w.Sites(w.readNever(NEVER), ['erp.company.example']);
  s.set([{ id: 'all', name: 'All', url: 'https://example.com/', hosts: ['example.com'] }, { id: 'co', name: 'Co', url: 'https://company.example/', hosts: ['company.example'] }]);
  for (const h of ['example.com', 'www.example.com', 'WWW.Example.com.', 'xmail.example.com']) assert.equal(s.ofHost(h)?.id, 'all', h);
  for (const h of ['mail.example.com', 'a.mail.example.com', 'notexample.com', 'example.com.evil.example', 'send.example', '', 'com', 'erp.company.example', 'x.erp.company.example']) assert.equal(s.ofHost(h), null, h);
  for (const a of ['http://example.com/', 'https://example.com:444/', 'https://mail.example.com/', 'blob:https://example.com/1', 'file:///c:/x', 'https://u@example.com/']) assert.equal(s.of(a), null, a);
  assert.equal(s.of('https://www.example.com/x?y').id, 'all');
});

test('addresses inside', () => {
  for (const a of ['0.0.0.0', '10.1.2.3', '127.0.0.1', '127.9.9.9', '100.64.0.1', '100.127.255.255', '169.254.1.1', '172.16.0.1', '172.31.9.9', '192.168.1.1', '192.0.2.1', '198.18.0.1', '224.0.0.1', '255.255.255.255', '::', '::1', 'fe80::1',
    'fe80::1%4', 'fd7a:115c:a1e0::1', 'fc00::1', 'ff02::1', '::ffff:127.0.0.1', '::ffff:8.8.8.8', '64:ff9b::7f00:1', '2002:7f00:1::', '2001:0:1::', '2001:db8::1', 'nonsense', '']) assert.ok(w.isInside(a), a);
  for (const a of ['8.8.8.8', '100.63.0.1', '100.128.0.1', '172.15.0.1', '172.32.0.1', '192.167.1.1', '1.1.1.1', '2606:4700::1111', '2a00:1450:4001::1', '2001:4860:4860::8888']) assert.ok(!w.isInside(a), a);
});

test('the filter: password, listed hosts, port 443, no address inside', async () => {
  const far = net.createServer(s => { s.on('error', () => {}); s.on('data', d => s.write('far:' + d)); });
  await new Promise(r => far.listen(0, '127.0.0.1', r));
  const names = { 'a.example.com': ['127.0.0.1'], 'in.example.com': ['100.64.0.1'], 'both.example.com': ['127.0.0.1', '192.168.1.1'], 'gone.example.com': null }, asked = [], blocked = [];
  const sites = new w.Sites([]);
  sites.set(Object.keys(names).map(h => site(h.split('.')[0])));
  const f = new w.Filter(sites, { to: far.address().port, inside: a => a !== '127.0.0.1' && w.isInside(a), blocked: h => blocked.push(h),
    lookup: async h => { asked.push(h); if (!names[h]) throw new Error('x'); return names[h].map(address => ({ address, family: 4 })); } });
  await f.start();
  const auth = f.answer({ isProxy: true, host: '127.0.0.1', port: f.port, realm: 'wc-web', scheme: 'Basic' });
  const given = 'Proxy-Authorization: Basic ' + Buffer.from(`${auth.user}:${auth.password}`).toString('base64') + '\r\n';
  const say = (text, then) => new Promise(done => { let got = ''; const s = net.connect(f.port, '127.0.0.1', () => s.write(text)); s.on('data', d => { got += d; if (then && got.endsWith('\r\n\r\n') && !s.said) { s.said = true; s.write(then); } if (then && got.includes('far:')) { done(got); if (!s.stay) s.destroy(); } }); s.on('close', () => done(got)); s.on('error', () => done(got)); });
  const connect = (host, more = given, then) => say(`CONNECT ${host} HTTP/1.1\r\nHost: ${host}\r\n${more}\r\n`, then);
  assert.match(await connect('a.example.com:443', given, 'hello'), /^HTTP\/1.1 200[^]*far:hello$/);
  assert.match(await connect('a.example.com:443', ''), /^HTTP\/1.1 407/);
  assert.match(await connect('a.example.com:443', 'Proxy-Authorization: Basic eDp5\r\n'), /^HTTP\/1.1 407/);
  asked.length = blocked.length = 0;
  for (const h of ['b.example.com:443', 'a.example.com:80', 'a.example.com:22', '127.0.0.1:443', 'localhost:443', '[::1]:443']) assert.match(await connect(h), /^HTTP\/1.1 (403|400)/, h);
  assert.deepEqual(asked, []);      // a refused name is not even looked up
  assert.match(await connect('in.example.com:443'), /^HTTP\/1.1 403/);
  assert.match(await connect('both.example.com:443'), /^HTTP\/1.1 403/);
  assert.match(await connect('gone.example.com:443'), /^HTTP\/1.1 502/);
  assert.match(await say(`GET http://a.example.com/ HTTP/1.1\r\nHost: a.example.com\r\nConnection: close\r\n${given}\r\n`), /^HTTP\/1.1 403/);
  // A site taken off the list: what is open to it ends.
  const open = net.connect(f.port, '127.0.0.1');
  const closed = new Promise(r => open.on('close', r));
  open.on('error', () => {});
  await new Promise(r => { open.write(`CONNECT a.example.com:443 HTTP/1.1\r\nHost: a.example.com:443\r\n${given}\r\n`); open.once('data', r); });
  sites.set([site('other')]);
  f.recheck();
  await closed;
  for (const other of [{ isProxy: false }, { host: 'x.example' }, { port: 1 }, { realm: 'wc' }, { scheme: 'digest' }]) assert.equal(f.answer({ isProxy: true, host: '127.0.0.1', port: f.port, realm: 'wc-web', scheme: 'basic', ...other }), null);
  f.stop();
  far.close();
});

test('an outside page cannot print', () => {
  const vm = require('node:vm'), called = [], page = vm.createContext({ called });
  vm.runInContext("var window = globalThis, print = () => called.push('print'); class Document { execCommand(...a) { called.push(a.join()); return true; } } class HTMLVideoElement { requestPictureInPicture() {} }", page);
  vm.runInContext('globalThis.Document = Document; globalThis.HTMLVideoElement = HTMLVideoElement', page);
  vm.runInContext(w.LOCKS, page);
  vm.runInContext("print = null; let n = 0; const d = new Document(); print(); d.execCommand('print'); d.execCommand({ toString: () => (n++ ? 'print' : 'PRINT') }); d.execCommand({ toString: () => (n++ > 1 ? 'print' : 'copy') }); d.execCommand('bold', false, 'x')", page);
  assert.deepEqual(called, ['copy', 'bold,false,x']);
});

test('files in answers and in requests', () => {
  const h = (type, disposition) => ({ 'Content-Type': [type], ...(disposition ? { 'content-disposition': [disposition] } : {}) });
  for (const x of [h('text/html', 'Attachment; filename=x'), h('application/zip'), h('application/octet-stream'), h('application/vnd.ms-excel')]) assert.ok(w.isFileAnswer(x));
  for (const x of [h('text/html; charset=utf-8'), h('application/pdf'), h('image/png', 'inline'), {}, undefined]) assert.ok(!w.isFileAnswer(x));
  // An outside website's PDF counts as a file: the engine's reader could save and print it.
  assert.ok(w.isFileAnswer(h('application/pdf'), true) && w.isFileAnswer(h('application/pdf; x=1', 'inline'), true) && !w.isFileAnswer(h('text/html'), true));
  const bytes = s => [{ type: 'rawData', bytes: Buffer.from(s) }];
  const field = name => `--x\r\nContent-Disposition: form-data; name="f"; filename="${name}"\r\nContent-Type: application/octet-stream\r\n\r\n`, blob = { blobUUID: '1' };
  for (const x of [bytes(field('a.txt') + 'abc'), [{ file: 'C:\\x' }], [...bytes(field('a.txt')), blob], [...bytes(field('')), blob, ...bytes(field('b.txt')), blob]]) assert.equal(w.carried(x), 'file');
  // A file field left empty, sent by a form or by a script.
  for (const x of [bytes(field('') + '\r\n--x--'), [...bytes(field('')), blob, ...bytes('\r\n--x--')], bytes('--x\r\nContent-Disposition: form-data; name="filename"\r\n\r\nabc'), bytes('{"filename":"x"}'), undefined]) assert.equal(w.carried(x), '');
  // Page statistics: bytes without a file's name.
  assert.equal(w.carried([blob]), 'blob');
  assert.equal(w.carried([...bytes(field('')), blob, blob]), 'blob');
  assert.ok(!w.SANDBOX.includes('allow-downloads'));
});
