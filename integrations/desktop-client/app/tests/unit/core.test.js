// The app's rules, without Electron and without a display: node --test
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const c = require('../../src/core.js');

const yes = (x, why) => assert.ok(x, why), not = (x, why) => assert.ok(!x, why), same = assert.deepEqual;
const base = { desk: 'https://erp.example.com/app' };
const read = more => c.parseConfig(JSON.stringify({ ...base, ...more })).config;
const NODE = { control_url: 'https://net.example.com', approval_url: 'https://erp.example.com/announce', hosts: ['erp.example.com:443=100.64.0.1:443', 'sso.example.com:443=100.64.0.1:443'],
  sign_in_site: 'https://sso.example.com', sites: ['https://chat.example.com', 'https://sso.example.com', 'https://erp.example.com', 'https://mail.example.com'] };

// held: c Ctrl, a Alt, s Shift
const key = (k, held = '', code = '') => ({ key: k, code, ctrl: held.includes('c'), alt: held.includes('a'), shift: held.includes('s') });
const R = (k, held, code) => c.route(key(k, held, code));

test('keys: the Desk\'s own, each with its word', () => {
  const word = (k, held, code) => { const w = c.deskWord(key(k, held, code)); assert.equal(R(k, held, code) === 'desk', !!w); return w; };
  same([word('Tab', 'c'), word('Tab', 'cs'), word(' ', 'a'), word('Home', 'a')], ['tab-next', 'tab-previous', 'commands', 'home']);
  // The key above Tab by its place, whatever is printed on it: English, German, French, Swedish, Japanese.
  for (const sign of ['`', '^', '²', '§', 'Dead', '半角']) {
    same([word(sign, 'c', 'Backquote'), word(sign, 'cs', 'Backquote')], ['app-next', 'app-previous']);
    assert.equal(word(sign, 'a', 'Backquote'), 'home');
    for (const held of ['', 's', 'as', 'ca', 'cas']) assert.equal(word(sign, held, 'Backquote'), '');
  }
  same([word('`', 'c', 'Quote'), word('`', 'a', 'Quote')], ['', '']);      // that sign elsewhere
  for (const held of ['', 's', 'a', 'as', 'ca', 'cas']) assert.equal(word('Tab', held), '');
  for (const held of ['', 's', 'c', 'as', 'ca']) same([word(' ', held), word('Home', held)], ['', '']);
});

test('keys: nobody\'s, the page\'s and the app\'s', () => {
  for (const held of ['a', 'as', 'ca', 'cas']) assert.equal(R('F4', held), 'nothing');
  for (const held of ['', 's', 'c', 'cs']) assert.equal(R('F5', held), 'nothing');
  for (const held of ['c', 'cs']) assert.equal(R('R', held), 'nothing');
  same([R('N', 'c'), R('BrowserRefresh', ''), R(' ', 'as')], ['nothing', 'nothing', 'nothing']);
  for (const k of ['PageUp', 'PageDown']) for (const held of ['a', 'c', 'cs', '']) assert.equal(R(k, held), 'page');
  for (const k of ['Tab', 'Home', 'F4', ' ', 'N', 'R', 'Meta', 'F1', 'F11', 'F12']) assert.equal(R(k, ''), 'page');
  for (const k of 'TWSHJDLOUCVXABIZY') assert.equal(R(k, 'c'), 'page');
  for (const k of 'NTWIJCV') assert.equal(R(k, 'cs'), 'page');
  for (const k of ['E', 'R', 'N', 'Tab', ' ', 'Home', '0', '+']) assert.equal(R(k, 'ca'), 'page');      // AltGr types characters
  same([R('P', 'c'), R('F', 'c'), R('=', 'c'), R('+', 'cs'), R('-', 'c'), R('0', 'c')], ['print', 'find', 'zoom-in', 'zoom-in', 'zoom-out', 'zoom-usual']);
  same([R('Tab', 's'), R('Home', 'c'), R('Tab', 'a')], ['page', 'page', 'page']);
});

test('keys: a letter is found on every keyboard', () => {
  const of = (k, code) => c.keyOf({ key: k, code, control: true, alt: false, shift: false }).key;
  same([of('r', 'KeyR'), of('к', 'KeyR'), of('Dead', 'KeyR'), of('a', 'KeyQ'), of(' ', 'Space'), of('F5', 'F5'), of('Tab', 'Tab'), of('.', 'KeyE')], ['R', 'R', 'R', 'A', ' ', 'F5', 'Tab', '.']);
});

test('what is typed after Alt+Space', () => {
  const h = new c.KeyHold();
  yes(!h.holds(5) && !h.start('tab-next', 5) && !h.start('home', 5) && !h.holds(6));
  let n = String(h.start('commands', 1000));
  yes(n === '1' && h.box && h.holds(1000) && h.holds(2499) && !h.holds(2500));
  for (const s of ['a', '\r', '\t', 'Enter', 'Dead', '\x1B', ' ', '\x7F', 'ä', 'b']) h.type(s);
  yes(h.said('7', 'box', true, 1100) === 'done' && h.holds(1100));      // an answer to another key
  same([h.said(n, 'page', false, 1100), h.said(n, 'desk', true, 1100), h.said(n, 'box', false, 1100)], ['ask', 'ask', 'ask']);
  yes(h.said(n, 'box', true, 1200) === 'type' && h.take() === 'a äb' && h.holds(1200));
  h.type('c');      // while those were on their way
  yes(h.said(n, 'box', true, 1210) === 'type' && h.take() === 'c');
  yes(h.said(n, 'box', true, 1220) === 'done' && !h.holds(1220));
  n = String(h.start('commands', 5000));
  h.type('x');
  yes(h.said(n, 'free', false, 5010) === 'done' && !h.holds(5010) && h.take() === '');
  h.start('commands', 6000);
  h.type('x');
  assert.equal(h.said('3', 'box', true, 7500), 'done');      // too late
  n = String(h.start('app-next', 8000));
  h.type('x');
  yes(!h.box && h.holds(8000) && h.take() === '');      // no box: letters go nowhere
  yes(h.said(n, 'desk', false, 8010) === 'ask' && h.said(n, 'desk', true, 8020) === 'done' && !h.holds(8020));
  n = String(h.start('app-previous', 9000));
  yes(h.said(n, 'page', false, 9010) === 'ask' && h.said(n, 'page', false, 9020) === 'done');
  h.start('app-next', 9100);
  yes(!h.start('tab-next', 9110) && !h.holds(9110));
  for (const k of ['Shift', 'Control', 'Alt', 'CapsLock', 'Meta']) yes(c.KeyHold.passes(k));
  for (const k of ['Enter', 'Tab', 'Escape', ' ', 'a', 'Delete', 'F5']) not(c.KeyHold.passes(k));
  same(c.parseDeskCall('held', ['12', 'box']), { what: 'held', id: '12', state: 'box' });
  same(c.parseDeskCall('keyTaken', ['k-12']), { what: 'keyTaken', id: 'k-12' });
  same(c.parseDeskCall('takesKeys', []), { what: 'takesKeys' });
  for (const a of [[], [''], [1], ['a b'], ['a'.repeat(65)], ['k1', 1]]) assert.equal(c.parseDeskCall('keyTaken', a), null);
  for (const a of [[12, 'box'], ['', 'box'], ['1', 'x'], ['1a', 'box'], ['12345678901', 'box'], ['1']]) assert.equal(c.parseDeskCall('held', a), null);
});

test('whose download it is', () => {
  const f = new c.FileRequests(), [a, b, d] = ['a', 'b', 'c'].map(x => `https://desk.example.com/${x}.csv`);
  yes(f.asked(a) && f.came(a, a) && f.asked(a) && f.asked(b) && f.asked(d));
  f.failed(d, d);
  f.signedOut(false);
  yes(!f.closed && !f.came(a, b) && f.came(a, a) && f.came(b, b) && f.came(d, d));      // sent on from one to the other: one download
  yes(f.asked(a));
  f.signedOut(true);
  f.signedOut(true);
  yes(f.closed && !f.asked(b) && !f.came(d, d));      // the old page is still there
  f.newPage();
  yes(!f.came(a, a) && f.asked(a) && f.came(a, a) && f.asked('data:text/csv,x') && f.came('data:text/csv,x', 'data:text/csv,x'));
});

test('links', () => {
  const { config: conf } = c.parseConfig(JSON.stringify({ ...NODE, desk: 'https://erp.example.com/place', sites: ['https://sso.example.com', 'https://files.example.com'] }));
  const erp = 'https://erp.example.com', files = 'https://files.example.com';
  const of = s => { const l = c.linkOf(conf, s); return l ? `${l.site}|${l.path}` : 'no'; };
  for (const [s, want] of [['/desk/user/x?a=1#b', '/desk/user/x?a=1#b'], ['/insights', '/insights'], ['/insights/x', '/insights/x'], ['/insights?a', '/insights?a'], ['/app/user/x', '/desk/user/x'],
    ['/place', ''], ['/place/', ''], ['/place#drive', ''], ['/place?x=1', ''], ['/place#open:/desk/x', '/desk/x'], ['/place?a=1&open=%2Fdesk%2Fx%3Fy#z', '/desk/x?y'],
    ['/place#open:https://other.example.com/desk/', ''], ['/place?open=%2Fdesk%2Fa%20b', ''], ['/place?reopen=/desk/x', '']]) assert.equal(of(erp + s), '|' + want, s);
  for (const s of ['/desk', '/insightsx', '/files/a.pdf', '/api/method/x', '/printview?a', '/login', '/', '/desk/a b', '/desk/a\\b', '/place2', '//desk/x', '/desk/' + 'x'.repeat(5000)]) assert.equal(of(erp + s), 'no', s);
  // Never one that calls something on the server, however it is written.
  for (const s of ['/desk/x?cmd=logout', '/desk/x?a=1&cmd=x', '/desk/x?CMD=x', '/desk/x?%63md=x', '/desk/x?%2563md=x', '/desk/x?a=1%26cmd=x', '/desk/x?cmd', '/desk/x?+cmd+=x', '/desk/x?a;cmd=x', '/desk/x#?cmd=x', '/insights?cmd=x', '/app/x?cmd=x', '/place?cmd=x', '/place#open:/desk/x?cmd=x', '/place?open=%2Fdesk%2Fx%3Fcmd%3Dx']) { assert.equal(of(erp + s), 'no', s); yes(c.hasCommand(erp + s), s); }
  assert.equal(of(files + '/f?cmd=x'), 'no');
  for (const s of ['/desk/cmd', '/desk/x?command=1', '/desk/x?a=cmd', '/desk/x?xcmd=1', '/desk/x?q=100%']) assert.equal(of(erp + s), '|' + s, s);
  // A file somebody sent: exactly this address.
  const sent = '/received-file?id=' + 'aZ0_-'.repeat(4);
  for (const s of [sent, sent + 'x'.repeat(120), '/place#open:' + sent]) assert.equal(of(erp + s), '|' + s.replace('/place#open:', ''), s);
  for (const s of [sent.slice(0, -1), sent + 'x'.repeat(121), sent + '&a=1', sent + '#a', sent + '%20', '/received-file', '/received-file/?id=' + 'a'.repeat(20), '/received-file?x=1&id=' + 'a'.repeat(20)]) assert.equal(of(erp + s), 'no', s);
  assert.equal(of(files + sent), files + '|' + sent);
  same([of(files + '/f/1?a#b'), of(files), of(files + '?a')], [files + '|/f/1?a#b', files + '|/', files + '|/?a']);
  for (const s of ['https://sso.example.com/if/user', 'https://other.example.com/desk/x', 'https://erp.example.com.other.example/desk/x', 'http://erp.example.com/desk/x', 'javascript:alert(1)', 'about:blank', '',
    files + '//other.example.com', 'blob:https://erp.example.com/1']) assert.equal(of(s), 'no', s);
  for (const s of ['/login', '/login/x', '/logout', '/api/method/x', '/?cmd=web_logout']) yes(c.leavesDesk(conf, erp + s));
  for (const s of ['/place', '/desk/x', '/loginx', '/files/a.pdf', '/printview']) not(c.leavesDesk(conf, erp + s));
  yes(c.leavesDesk(conf, 'https://sso.example.com/x') && !c.leavesDesk(conf, files + '/login') && !c.leavesDesk(conf, 'about:blank'));
  const taken = (s, from) => c.takenLink(conf, s, from);
  for (const s of ['/desk/x', '/place', '/me', '/files/a.pdf']) yes(taken(erp + s, null));
  yes(taken(files + '/f/1', null) && taken(erp + '/desk/x', files + '/f') && taken(files + '/f/1', erp + '/desk/x'));
  for (const s of ['/login', '/api/method/x']) not(taken(erp + s, null) || taken(erp + s, files + '/f'));
  for (const s of ['https://sso.example.com/x', 'https://other.example.com/x', 'about:blank', 'blob:https://erp.example.com/1', 'javascript:alert(1)', '']) not(taken(s, null) || taken(s, files + '/f'));
  not(taken(files + '/f/2', files + '/f/1') || taken(erp + '/desk/y', erp + '/desk/x') || taken(erp + '/me', files + '/f') || taken(erp + '/place', files + '/f'));
  not(taken(erp + '/desk/x', 'https://sso.example.com/x') || taken(erp + '/desk/x', 'about:blank'));
});

test('no key hook, no debugging port, no weaker sandbox in the sources', () => {
  const folder = path.join(__dirname, '../../src'), files = fs.readdirSync(folder).filter(f => f.endsWith('.js'));
  yes(files.length >= 1);
  for (const f of files) {
    const text = fs.readFileSync(path.join(folder, f), 'utf8');
    for (const word of ['globalShortcut', 'uiohook', 'SetWindowsHook', 'no-sandbox', 'nodeIntegration: true', 'contextIsolation: false', 'sandbox: false', 'webSecurity: false', 'ignore-certificate-errors',
      'allowRunningInsecureContent: true', '@electron/remote', 'webviewTag: true', 'openDevTools', 'shell.openPath', 'showItemInFolder']) not(text.includes(word), `${f}: ${word}`);
  }
});

test('addresses', () => {
  same([c.parseAddress('https://ERP.example.com:443/app?x=1#y').origin, c.parseAddress('https://a.example:444').origin, c.parseAddress('https://a.example').path], ['https://erp.example.com', 'https://a.example:444', '/']);
  for (const s of ['', 'a.example', 'https://', 'https://u:p@a.example/', 'https://a.example:0/', 'https://a.example:x/', 'https://a.example:70000/', 'file:///C:/x', 'javascript:alert(1)', 'https://a b/',
    'https://a.example\\@b.example/', 'https:/a.example/', 'https://[::1]/', null, 5]) assert.equal(c.parseAddress(s), null, String(s));
  yes(c.isAppAddress('http://localhost:8080/') && !c.isAppAddress('http://a.example/'));
});

test('settings', () => {
  const example = c.parseConfig(fs.readFileSync(path.join(__dirname, '../../config.example.json'), 'utf8')).config;
  yes(example && example.hasNode && example.offline_hours === 12 && example.hostNames.length === 3 && example.sign_in_site === 'https://sso.example.com' && example.chat_site === 'https://chat.example.com');
  const plain = read({ update_url: 'https://x.example' });      // the updater's own settings are in the same file
  yes(plain && !plain.hasNode && plain.offline_hours === 12);
  same(plain.sites, ['https://erp.example.com']);
  yes(c.parseConfig('\uFEFF' + JSON.stringify(base)).config);
  for (const s of ['', 'not json', '[]', '{}', '{"desk":5}', '{"desk":"http://private.example"}', '{"desk":"https://user:pw@erp.example.com"}']) {
    const { config, problem } = c.parseConfig(s);
    yes(!config && problem && !problem.includes('private') && !problem.includes('pw'), s);
  }
  for (const more of [{ sites: ['https://a.example/x'] }, { sites: ['http://a.example'] }, { sites: [null] }, { sites: 'https://a.example' }, { offline_hours: 13 }, { offline_hours: -1 }, { offline_hours: '12' },
    { offline_hours: 1.5 }, { support_consent_seconds: 9 }, { support_session_minutes: 61 }, { support_admins: 'x' }, { hosts: ['a.example:443=100.64.0.1:443'] }, { control_url: 'https://net.example.com' },
    { control_url: 'http://net.example.com', hosts: ['a.example:443=100.64.0.1:443'] }]) not(read(more), JSON.stringify(more));
  const node = (entry, approval_url) => !!read({ control_url: 'https://net.example.com', approval_url, hosts: [entry] });
  const announce = 'https://erp.example.com/announce', first = 'ERP.example.com:443=100.64.0.1:443';
  yes(node(first, announce));
  for (const entry of ['erp.example.com=100.64.0.1:443', 'erp.example.com', 'erp.example.com:443=192.0.2.1:443', 'erp.example.com:443=100.64.0.1', 'erp.example.com:0=100.64.0.1:443',
    'erp.example.com:443=other.example.com:443', 'a b:443=100.64.0.1:443', 'erp.example.com:443=100.128.0.1:443', 'erp.example.com:443=100.64.0.01:443', 'erp.example.com:443=100.64.0.1.1:443',
    'other.example.com:443=100.64.0.1:443']) not(node(entry, announce), entry);
  for (const a of ['', 'https://erp.example.com', 'https://other.example.com/announce', 'http://erp.example.com/announce']) not(node(first, a), a);
  const signIn = sign_in_site => read({ control_url: 'https://net.example.com', approval_url: announce, hosts: [first, 'SSO.example.com:443=100.64.0.1:443'], sign_in_site });
  const s = signIn('https://sso.example.com/');
  yes(s.sign_in_site === 'https://sso.example.com' && c.decide(s, { address: 'https://sso.example.com/x' }) === 'load' && signIn('https://erp.example.com'));
  for (const bad of ['https://other.example.com', 'https://sso.example.com:444', 'http://sso.example.com', 'https://sso.example.com/x', 'sso.example.com', 'https://so.example.com']) not(signIn(bad), bad);
  not(read({ sign_in_site: 'https://erp.example.com' }));      // without hosts
});

test('settings for calls, and who may have the camera', () => {
  const chat = (chat_site, call_server) => c.parseConfig(JSON.stringify({ ...base, ...NODE, chat_site, call_server }));
  const conf = chat('https://CHAT.example.com/', '100.64.0.9:3478').config, plain = read(NODE);
  yes(conf.chat_site === 'https://chat.example.com' && conf.call_server === '100.64.0.9:3478' && plain && chat('', '').config);
  for (const [a, b] of [['https://chat.example.com', ''], ['https://chat.example.com', undefined], [undefined, '100.64.0.9:3478'], [5, '100.64.0.9:3478']]) not(chat(a, b).config);
  for (const site of ['https://other.example.com', 'chat.example.com', 'http://chat.example.com', 'https://chat.example.com/x', 'https://chat.example.com:444', 'https://erp.example.com', 'https://sso.example.com'])
    not(chat(site, '100.64.0.9:3478').config, site);
  for (const server of ['100.64.0.9', '192.0.2.1:3478', '100.64.0.9:0', '100.64.0.9:70000', 'call.example.com:3478', '127.0.0.1:3478', '100.64.0.9:3478:1', ':3478']) {
    const { config, problem } = chat('https://chat.example.com', server);
    yes(!config && !problem.includes('example') && !problem.includes('192.'), server);
  }
  not(read({ sites: ['https://chat.example.com'], chat_site: 'https://chat.example.com', call_server: '100.64.0.9:3478' }));      // no node
  yes(c.isChat(conf, 'https://chat.example.com/x?y#z'));
  for (const s of ['https://erp.example.com/', 'about:blank', 'https://chat.example.com:444/', '']) not(c.isChat(conf, s));
  not(c.isChat(plain, 'https://chat.example.com/') || c.isChat(plain, ''));
  const all = ['microphone', 'camera', 'sound', 'screen'];
  for (let n = 0; n < 16; n++) {
    const asked = all.filter((_, i) => n & (1 << i)), right = n >= 1 && n <= 3 ? 'give' : n === 8 || n === 12 ? 'pick' : 'no';
    assert.equal(c.mayCapture(conf, 'https://chat.example.com/', asked), right);
    for (const o of ['https://erp.example.com/', 'https://mail.example.com/', 'https://sso.example.com/', 'https://other.example.com/', 'https://xchat.example.com/', 'http://chat.example.com/', 'null', ''])
      assert.equal(c.mayCapture(conf, o, asked), 'no');
    assert.equal(c.mayCapture(plain, 'https://chat.example.com/', asked), 'no');
  }
});

test('words for the log, and whose files may come', () => {
  const conf = read({ sites: ['https://a.example.com', 'https://b.example.com:444'] });
  for (const [s, k] of [['https://erp.example.com/app/person?code=1#token=2', 'desk'], ['https://a.example.com/s/share-token', 'own site 1'], ['https://b.example.com:444/x', 'own site 2'],
    ['blob:https://a.example.com/1', 'own site 1'], ['https://b.example.com/x', 'outside'], ['https://out.example/written-by-a-page', 'outside'], ['data:text/html,private', 'outside'], ['', 'outside'],
    ['https://wc.invalid/start.html', 'own page']]) assert.equal(c.kindOf(conf, s), k);
  assert.equal(c.kindOf({ ...conf, sign_in_site: 'https://a.example.com' }, 'https://a.example.com/flow'), 'sign-in site');
  for (const s of ['https://erp.example.com/f.pdf', 'https://a.example.com/f', 'blob:https://erp.example.com/1', 'data:text/csv,a']) yes(c.mayDownload(conf, s), s);
  for (const s of ['https://out.example/f.pdf', 'https://b.example.com/f', 'http://erp.example.com/f', 'blob:https://out.example/1', 'blob:null/1', 'file:///C:/f', 'ftp://a.example.com/f', '']) not(c.mayDownload(conf, s), s);
});

test('support\'s question', () => {
  const q = new c.SupportQuestion();
  yes(!q.open && !q.counts(true, '', 5000) && !q.counts(false, '', 5000));
  q.ask('s1', 'A');
  yes(q.open && !q.counts(true, 's1', 5000) && q.counts(false, 's1', 5000));      // not in front yet
  q.shown(5000);
  yes(!q.counts(true, 's1', 5999) && q.counts(true, 's1', 6000) && q.counts(false, 's1', 5000));
  q.shown(7000);      // it was behind something
  yes(!q.counts(true, 's1', 7500) && q.counts(true, 's1', 8000));
  q.hidden();
  not(q.counts(true, 's1', 99000));
  q.clear();
  q.ask('s2', 'B');      // a press on the page that still showed s1 is no answer to s2
  q.shown(9000);
  yes(!q.counts(true, 's1', 20000) && !q.counts(false, 's1', 20000) && !q.counts(true, '', 20000) && q.counts(true, 's2', 20000));
});

test('where the window may go', () => {
  const conf = read({ sites: ['https://sso.example.com'] });
  const go = (address, frame, click, redirect) => c.decide(conf, { address, frame, click, redirect });
  for (const [s, f, k, r] of [['https://erp.example.com/x?y', 0, 0, 0], ['https://sso.example.com/', 1, 0, 1], ['blob:https://erp.example.com/1', 0, 0, 0], ['about:blank', 0, 0, 0], ['about:srcdoc', 1, 0, 0],
    ['chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html', 1, 0, 0]]) assert.equal(go(s, !!f, !!k, !!r), 'load', s);
  same([go('https://out.example/', false, true, false), go('http://out.example/', true, true, false)], ['web', 'web']);
  same([go('https://out.example/', false, false, false), go('https://out.example/', false, true, true)], ['block', 'block']);      // no click; the server sent it on
  for (const s of ['http://erp.example.com/', 'https://erp.example.com:444/', 'https://erp.example.com.evil.example/', 'https://erp.example.com@evil.example/']) assert.equal(go(s, false, false, false), 'block');
  for (const s of ['file:///C:/x', 'chrome://settings', 'chrome://print/', 'data:text/html,x', 'javascript:1', 'ms-settings:x', 'http://127.0.0.1:9/', 'https://wc.invalid/start.html', 'blob:https://out.example/1',
    'chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/index.html', 'devtools://devtools/x']) assert.equal(go(s, false, true, false), 'block', s);
});

test('the way to the node', () => {
  const rule = new c.ProxyRule(['erp.example.com'], 50000, 'pw'), closed = new c.ProxyRule(['erp.example.com']);
  const pac = r => new Function(r.script() + '; return FindProxyForURL;')();
  same([pac(rule)('', 'erp.example.com'), pac(rule)('', 'ERP.example.com.'), pac(rule)('', 'x.example.com'), pac(rule)('', 'constructor')], ['PROXY 127.0.0.1:50000', 'PROXY 127.0.0.1:50000', 'DIRECT', 'DIRECT']);
  assert.equal(pac(closed)('', 'erp.example.com'), 'PROXY 127.0.0.1:9');
  yes(!rule.script().includes('pw') && rule.covers('ERP.example.com.') && !rule.covers('example.com'));
  const good = { isProxy: true, host: '127.0.0.1', port: 50000, realm: 'wc', scheme: 'Basic' };
  assert.equal(rule.answer(good), 'pw');
  for (const other of [{ isProxy: false }, { host: '192.0.2.1' }, { port: 50001 }, { realm: 'other' }, { scheme: 'digest' }]) assert.equal(rule.answer({ ...good, ...other }), null);
  assert.equal(closed.answer({ ...good, port: 0 }), null);
  for (let i = 0; i < 1000; i++) { yes(rule.answer(good)); rule.accepted(); }
  let given = 0;
  for (let i = 0; i < 1000; i++) if (rule.answer(good)) given++;
  assert.equal(given, 200);
  assert.equal(c.resolverRules(['a.example', 'b.example']), 'MAP a.example ~NOTFOUND , MAP b.example ~NOTFOUND');
});

test('the node\'s lines', () => {
  const conf = { control_url: 'https://net.example.com', hosts: ['erp.example.com:443=100.64.0.1:443'], support_admins: [], support_consent_seconds: 30, support_session_minutes: 60, approval_url: 'x', call_server: '' };
  const start = { proxy_password: 'p', helper_token: 'h', call_password: 'q', state_dir: 'C:\\s', device_name: 'PC "1"\n', downloads_dir: 'C:\\d' };
  const line = c.nodeHello(conf, start), sent = JSON.parse(line);
  not(line.includes('\n'));
  same(Object.keys(sent).sort(), ['approval_url', 'control_url', 'device_name', 'downloads_dir', 'helper_token', 'hosts', 'proxy_password', 'state_dir', 'support_admins', 'support_consent_seconds', 'support_session_minutes', 't', 'v']);
  const calls = JSON.parse(c.nodeHello({ ...conf, call_server: '100.64.0.9:3478' }, start));
  yes(Object.keys(calls).length === Object.keys(sent).length + 2 && calls.call_server === '100.64.0.9:3478' && calls.call_password === 'q');
  const of = o => c.parseNodeLine(typeof o === 'string' ? o : JSON.stringify(o));
  same(of({ t: 'ports', proxy: 51234, helper: 51235, calls: 51236 }), { t: 'ports', proxy: 51234, helper: 51235, calls: 51236 });
  for (const odd of [80, '51236', 70000, null, undefined]) assert.equal(of({ t: 'ports', proxy: 51234, calls: odd }).calls, 0);
  for (const s of [{ t: 'ports', proxy: 80 }, { t: 'ports', proxy: '51234' }, { t: 'ports', proxy: 70000 }, [1], 'nonsense', '', 'null', { t: 'new' }, { t: 'state', state: 'odd' }, { t: 'support_ask', name: 'x' },
    { t: 'support_cover_ok' }, { t: 'support_cover_ok', seq: '1' }, { t: 'support_cover_ok', seq: -1 }, 'x'.repeat(70000)]) assert.equal(of(s), null);
  same(of({ t: 'state', state: 'needs_approval', code: 'AB12' }), { t: 'state', state: 'needs_approval', code: 'AB12' });
  same(of({ t: 'support_ended', id: '1', reason: 'ended_helper' }).reason, 'ended_helper');
  same(of({ t: 'support_ended', id: '1', reason: '<b>' }).reason, 'lost');
  same(of({ t: 'support_cover_ok', seq: 4 }), { t: 'support_cover_ok', seq: 4 });
  same([c.restartPause(0), c.restartPause(3), c.restartPause(99)], [1, 15, 60]);
});

test('what the Desk may say', () => {
  const ok = (n, ...a) => c.parseDeskCall(n, a);
  same(ok('notify', 'mail', 3), { what: 'notify', kind: 'mail', count: 3 });
  for (const a of [['mail', -1], ['mail', '3'], ['mail', 1.5], ['mail'], ['other', 1], ['toString', 1], [1, 1], ['mail', 1, 1]]) assert.equal(c.parseDeskCall('notify', a), null);
  assert.equal(c.parseDeskCall('notify', {}), null);
  same(ok('unsaved', ['Mail', '']).names, ['Mail']);
  yes(!ok('unsaved', 'Mail') && !ok('unsaved', [1]) && !ok('unsaved', Array(51).fill('a')));
  const kept = ok('keepOffline', [{ title: 'a', detail: 'b' }], [{ title: 'c' }]);
  same(kept, { what: 'keepOffline', inbox: [{ title: 'a', detail: 'b' }], tasks: [{ title: 'c', detail: '' }] });
  const many = (n, title) => !!ok('keepOffline', Array.from({ length: n }, () => ({ title })), []);
  yes(many(50, '€'.repeat(200)) && !many(51, 'a') && !many(1, '€'.repeat(201)) && many(0, '') && !ok('keepOffline', [{ detail: 'b' }], []) && !ok('keepOffline', []));
  yes(ok('signedOut') && !ok('signedOut', 1) && !ok('run') && !ok('unsaved', ['x'.repeat(c.CALL_MOST)]) && ok('lock') && ok('restartForUpdate') && ok('hello'));
  yes(ok('web.open', 1, 'bank-1') && !ok('web.open', 0, 'bank-1') && !ok('web.open', 'bank-1') && !ok('web.open') && ok('web.sites', []) && !ok('web.sites', {}) && ok('web.show') && ok('web.hide') && ok('support.open', 'HR-1') && !ok('support.open', 5) && ok('support.close'));
  const cover = o => { const r = ok('support.cover', o); return r && r.cover; };
  same(cover({ seq: 1, all: true, boxes: [[1, 2, 3, 4]] }), { seq: 1, all: true, boxes: [] });
  same(cover({ seq: 2, boxes: [[1, -2, 3, 4]] }), { seq: 2, all: false, boxes: [[1, -2, 3, 4]] });
  for (const o of [null, {}, { seq: 1 }, { seq: '1', all: true }, { seq: 1, boxes: [[1, 2, 3]] }, { seq: 1, boxes: [[1, 2, -3, 4]] }, { seq: 1, boxes: [[1, 2, 3, 4.5]] }, { seq: 1, boxes: Array(33).fill([0, 0, 1, 1]) },
    { seq: 1, all: 1, boxes: 'x' }]) assert.equal(cover(o), null, JSON.stringify(o));
  for (const kind of ['approval', 'mail', 'chat', 'task', 'file', 'signin', 'help']) yes(c.noticeText(kind));
  assert.equal(c.noticeText('help'), 'Someone is seeking help.');
  const t = new c.Notices();
  same([t.tell('mail', 2, false), t.tell('mail', 2, true), t.tell('mail', 3, true), t.tell('mail', 1, true), t.tell('task', 1, true), t.tell('chat', 0, true)], [false, false, true, false, true, false]);
});

test('the notice of a call', () => {
  const ok = a => c.parseDeskCall('call', [a]), call = (name, room = false, left = 90000) => ok({ name, room, left });
  same(ok(null), { what: 'call', call: null });
  same(call('Ravi'), { what: 'call', call: { name: 'Ravi', room: false, left: 90000 } });
  for (const bad of [{}, 'Ravi', { name: 'Ravi', room: 1, left: 5 }, { name: 'Ravi', room: true }, { name: 'Ravi', room: true, left: 0 }, { name: 'Ravi', room: true, left: 600001 }, { name: 'Ravi', room: true, left: 1.5 },
    { name: ' \u200b\n', room: true, left: 5 }, { name: 'x'.repeat(201), room: true, left: 5 }]) assert.equal(ok(bad), null, JSON.stringify(bad));
  assert.equal(c.parseDeskCall('call', []), null);
  same(call('A\n\u202eB' + 'c'.repeat(100)).call.name, 'A B' + 'c'.repeat(77));
  assert.equal(c.noticeText('call'), null);      // never without its own words
  const n = new c.CallNotice(), set = (name, now, room = false, left = 90000) => n.set({ name, room, left }, now);
  set('Ravi', 0);
  same([n.look(1, false, false), n.look(2, true, false), n.text, n.look(3, true, false)], ['', 'show', 'Ravi is calling.', '']);
  n.set(null);
  same([n.look(4, true, false), n.look(5, true, false)], ['take', '']);
  set('Accounts', 10, true);
  same([n.look(11, true, true), n.look(12, true, false), n.text], ['', 'show', 'Call started in Accounts.']);      // locked, then unlocked
  same([n.look(13, true, true), n.look(14, true, false), n.look(15, false, false)], ['take', 'show', 'take']);
  same([n.look(90010, true, false), n.text], ['', '']);      // its time is up
  set('Ravi', 100000);
  same([n.look(100001, true, true), n.look(190000, true, false)], ['', '']);      // unlocked too late
  set('Ravi', 200000);
  n.look(200001, true, false);
  set('Meera', 200002);
  same([n.look(200003, true, false), n.text], ['show', 'Meera is calling.']);
});

test('what our own pages may say', () => {
  const say = (page, ...a) => c.parsePageCall(page, 'act', a);
  same(say('support-ask', 'allow', 's1'), { what: 'act', act: 'allow', id: 's1' });
  for (const a of [['allow'], ['allow', ''], ['allow', 1], ['allow', 's1', 's2']]) assert.equal(say('support-ask', ...a), null);      // which question?
  yes(!say('support-bar', 'end_support', 's1') && say('support-bar', 'end_support') && !say('start', 'allow') && !say('unsaved', 'keep_working close_anyway') && !say('constructor', 'x') && !say('unsaved', 'constructor'));
  yes(say('silent', 'wait') && say('silent', 'load_again') && !say('silent', 'load_again', '1') && !say('silent', 'close'));
  yes(say('paused', 'close') && !say('paused', 'update_now') && !say('download', 'open_file') && say('download', 'close') && c.parsePageCall('start', 'hello', []));
  yes(!c.isPage('strip') && say('web', 'back', 'bank').act === 'back' && !say('web', 'back') && say('web', 'open_site', 'bank').id === 'bank' && say('find', 'find', '') && say('pick', 'pick', '0') && !say('web', 'open_site') && !say('web', 'open_site', '') && !say('start', 'open_site', 'x') && !say('find', 'pick', '0') && !say('constructor', 'open_site', 'x'));
  assert.equal(c.pageFileType('start.html'), 'text/html');
  for (const f of ['', '.html', '../config.json', 'config.json', 'a/b.html', 'A.html', 'a.html/', 'a..html', 'README.md', 'a.constructor']) assert.equal(c.pageFileType(f), '');
});

test('a sign-in that failed', () => {
  const conf = { desk: 'https://desk.example.com/app', deskOrigin: 'https://desk.example.com', sign_in_site: '' }, back = 'https://desk.example.com/api/method/frappe.integrations.oauth2_logins.custom/authentik';
  const failed = (s, n) => c.signInFailed(conf, s, n);
  yes(failed(back + '?error=access_denied&state=x', 200) && failed(back + '?state=x&error=x', 200) && failed(back + '?code=x', 403) && !failed(back + '?code=x&my_error=1', 200));
  yes(!failed('https://auth.example.com/flow', 403) && !c.atSignIn(conf, 'https://auth.example.com/flow'));
  conf.sign_in_site = 'https://auth.example.com';
  yes(failed('https://auth.example.com/flow', 403) && c.atSignIn(conf, 'https://auth.example.com/flow?x') && !failed('https://auth.example.com/flow?error=x', 200));
  yes(!failed('https://files.example.com/x', 403) && !c.atSignIn(conf, 'https://files.example.com/x') && !c.atSignIn(conf, 'https://desk.example.com/login') && !c.atSignIn(conf, 'https://auth.example.com:444/flow'));
  yes(failed('https://desk.example.com/login', 417) && !failed('https://desk.example.com/app', 403) && !failed('https://desk.example.com/api/method/other', 404));
  conf.sign_in_site = 'https://desk.example.com';
  yes(c.atSignIn(conf, 'https://desk.example.com/login') && !c.atSignIn(conf, 'https://desk.example.com/app'));
});

test('the last copy', () => {
  const hour = 3600000, o = new c.OfflineCopy();
  o.keep([{ title: 'a', detail: 'b' }], [], 5);
  o.check(5 + 12 * hour - 1, 12);
  same(o.items(), { inbox: [{ title: 'a', detail: 'b' }], tasks: [] });
  o.check(5 + 12 * hour, 12);
  yes(o.empty);
  o.keep([{ title: 'a', detail: '' }], [], 5);
  o.check(5, 0);
  yes(o.empty);
});

test('names and types of files', () => {
  for (const [given, want] of [['invoice.pdf', 'invoice.pdf'], ['..\\..\\evil.exe', 'evil.exe'], ['../../evil.exe', 'evil.exe'], ['C:\\Windows\\x.dll', 'x.dll'], ['a:b?.txt', 'a_b_.txt'], ['NUL.txt', '_NUL.txt'], ['com1', '_com1'],
    ['name.txt. . ', 'name.txt'], ['..', 'download'], ['', 'download'], ['a\u202Egpj.exe', 'a_gpj.exe'], ['x'.repeat(115) + '.lnk.' + 'y'.repeat(40), 'x'.repeat(115) + '.lnk']]) assert.equal(c.fileName(given), want);
  yes(c.fileName('x'.repeat(500) + '.pdf').length < 140);
  for (const [p, t] of [['C:\\d.x\\a', ''], ['C:\\d\\a.PDF', 'pdf'], ['a.js. . ', 'js'], ['a.exe:b.pdf', 'exe'], ['a.pdf::$DATA', 'pdf'], ['.lnk', 'lnk'], ['a.tar.gz', 'gz'], ['', '']]) assert.equal(c.fileType(p), t);
  for (const t of ['a.lnk', 'a.LNK', 'a.url', 'a.scf', 'a.pif', 'a.website', 'a.library-ms', 'a.Library-MS', 'a.search-ms', 'a.searchConnector-ms', 'a.theme', 'a.themepack', 'a.deskthemepack', 'a.pdf.lnk', 'a.url. ', 'a.scf:x.pdf',
    'desktop.ini', 'Desktop.INI', 'desktop.ini.', 'a.{645FF040-5081-101B-9F08-00AA002F954E}']) yes(c.reachesOut(t), t);
  for (const t of ['a.lnk.pdf', 'download', 'theme', 'a.ini', 'my desktop.ini', 'a.exe', 'a.zip', 'a', 'a {1}.pdf']) not(c.reachesOut(t), t);
  const a = 'https://x.example/files/Plan%20A.pdf?x=1';
  same([c.nameFrom('', a), c.nameFrom('attachment', a), c.nameFrom('attachment; filename="a \\"b\\".pdf"', a), c.nameFrom('attachment; filename=b.csv; x=1', a), c.nameFrom("attachment; filename=\"x\"; filename*=UTF-8''%E2%82%AC.pdf", a),
    c.nameFrom("attachment; filename*=UTF-8''..%2F..%2Fx.exe", a), c.nameFrom('', 'blob:https://x.example/1')], ['Plan A.pdf', 'Plan A.pdf', 'a _b_.pdf', 'b.csv', '€.pdf', 'x.exe', 'download']);
});

test('the environment and the start arguments', () => {
  for (const v of ['SSLKEYLOGFILE', 'SslKeyLogFile', 'CHROME_LOG_FILE', 'CHROME_HEADLESS', 'GOOGLE_API_KEY', 'VK_ADD_LAYER_PATH', 'VK_INSTANCE_LAYERS', 'ANGLE_DEFAULT_PLATFORM', 'GODEBUG', 'ELECTRON_RUN_AS_NODE', 'NODE_OPTIONS',
    'NODE_EXTRA_CA_CERTS']) yes(c.weakensUs(v), v);
  for (const v of ['PATH', 'TEMP', 'LOCALAPPDATA', 'HTTPS_PROXY', 'MY_SSLKEYLOGFILE', 'VK', '']) not(c.weakensUs(v), v);
  same(c.badArguments(['--autostart']), []);
  for (const a of ['--remote-debugging-port=9222', '--inspect', '--no-sandbox', '--proxy-server=x', 'https://x.example', '--js-flags=x', '--Autostart']) same(c.badArguments(['--autostart', a]), [a]);
});

test('versions, the pause and the updater\'s files', () => {
  yes(c.compareVersions('0.10', '0.9') > 0 && c.compareVersions('v1.0', '1.0.0') === 0 && c.compareVersions('1.2.3', '1.3') < 0);
  const old = '{"version":"0.3.0","after":"2026-12-24"}';
  yes(c.isTooOld(old, '0.2.9', '2026-12-25') && !c.isTooOld(old, '0.2.9', '2026-12-24') && !c.isTooOld(old, '0.3.0', '2027-01-01') && !c.isTooOld('{"version":"9"}', '0.1', '2027-01-01') && !c.isTooOld('x', '0.1', '2027-01-01'));
  same([c.readyVersion('{"version":"0.3.0"}', '0.2.0'), c.readyVersion('{"version":"0.2.0"}', '0.2.0'), c.readyVersion('{"version":"<b>9"}', '0.2.0'), c.readyVersion(null, '1')], ['0.3.0', '', '', '']);
  const minute = 60000, w = new c.PauseWait();
  yes(!w.waits(false, true, 1000) && !w.waits(true, false, 1000));                    // no pause; nothing open: at once
  yes(w.waits(true, true, 5000) && w.waits(true, true, 5000 + 15 * minute));          // from here 30 minutes; asked again
  yes(!w.waits(true, false, 5000 + 16 * minute) && w.waits(true, true, 5000 + 17 * minute) && w.waits(true, true, 4999 + 30 * minute));      // the page claims work again: the same 30 minutes
  yes(!w.waits(true, true, 5000 + 30 * minute) && w.over(5000 + 30 * minute) && !w.waits(true, true, 5000 + 600 * minute));                   // the PC slept in between
  yes(!w.waits(false, true, 5000 + 601 * minute) && !w.over(5000 + 601 * minute) && w.waits(true, true, 5000 + 602 * minute) && !w.waits(true, true, 5000 + 632 * minute));      // lifted, and set again: anew
  const left = new c.PauseWait();
  same([left.left(9000), left.waits(true, true, 5000), left.left(5000), left.left(5000 + 15 * minute), left.left(5000 + 40 * minute)], [1800, true, 1800, 900, 0]);
  const t = c.pauseTry.read(c.pauseTry.write({ good: '2027-01-10T12:00:00Z', until: '1000300' }));
  same(t, { good: '2027-01-10T12:00:00Z', until: '1000300' });
  yes(c.pauseTry.startsAway(t, 1000000) && !c.pauseTry.startsAway(t, 1000300) && !c.pauseTry.startsAway(t, 999999));      // too late; the clock was set back
  yes(!c.pauseTry.startsAway({ good: '', until: '' }, 0) && !c.pauseTry.startsAway({ good: '', until: '12x' }, 0) && !c.pauseTry.read('{"good":"a"}') && !c.pauseTry.read('x'));
  same([c.lastGood('{"last_good":"2027-01-10T12:00:00Z","reason":"ok"}'), c.lastGood('{}'), c.lastGood('x')], ['2027-01-10T12:00:00Z', '', '']);
});

test('the Desk hears where a file came from, without what follows the question mark', () => {
  assert.equal(c.fromOf('https://files.example.com/remote.php/dav/spaces/a/b%20c.pdf?signature=secret#x'), 'https://files.example.com/remote.php/dav/spaces/a/b%20c.pdf');
  assert.equal(c.fromOf('https://me:pw@files.example.com/a'), 'https://files.example.com/a');
  assert.equal(c.fromOf('blob:https://files.example.com/1234'), 'https://files.example.com');
  assert.equal(c.fromOf('no address'), '');
});

test('after a sign-out: whose cookies go', () => {
  const at = (name, at) => ({ name, domain: '.example.com', path: '/', at }), all = [at('sid', 0), at('sid2', 90), at('new', 100), at('later', 150), at('unformat_client', 0), at('cloud_logout_epoch', 0), at('cloud_signed_out_elsewhere', 5)];
  same(c.cookiesToGo(all, 100).map(x => x.name), ['sid', 'sid2']);
  const late = [{ name: 'sid', value: 'his', at: 200 }, { name: 'sid', value: 'new', at: 200 }, { name: 'other', value: 'his', at: 200 }];
  same(c.cookiesToGo(late, 100, new Set(['his'])), [late[0]]);
  yes(c.reaches({ domain: '.example.com' }, 'https://sso.example.com/x') && c.reaches({ domain: 'sso.example.com' }, 'https://sso.example.com/x'));
  not(c.reaches({ domain: 'mail.example.com' }, 'https://sso.example.com/x') || c.reaches({ domain: 'xample.com' }, 'https://sso.example.com/') || c.reaches({ domain: '.o.example.com' }, 'https://sso.example.com/'));
});

test('the same person: the same sign-in at the ERP, or the same user named twice', () => {
  yes(c.samePerson({ sid: 'a', user: 'one' }, { sid: 'b', user: 'one' }) && c.samePerson({ sid: 'a', user: '' }, { sid: 'a', user: 'one' }));
  for (const [a, b] of [[{ sid: 'a', user: 'one' }, { sid: 'b', user: 'two' }], [{ sid: 'a', user: '' }, { sid: 'b', user: 'one' }], [{ sid: '', user: '' }, { sid: '', user: '' }], [{}, { sid: 'a', user: 'one' }],
    [{ sid: 'Guest', user: 'Guest' }, { sid: 'Guest', user: 'Guest' }]]) not(c.samePerson(a, b), JSON.stringify([a, b]));
});

test('copies of the screen: blocked, but for the setting and a whole screen that is shared', () => {
  const b = new c.CopyBlock(), whole = { id: 'screen:0:0', display_id: '7' };
  same([b.open('7', 0), b.runs('f', true, 0), b.open('7', 0)], ['', false, ''], 'a page cannot ask by itself');
  b.picked('f', { id: 'window:9:0', display_id: '' }, 0);
  same([b.runs('f', true, 0), b.open('7', 0)], [false, ''], 'another window needs no pause');
  b.picked('f', whole, 0);
  same([b.open('7', 1), b.runs('g', true, 1), b.runs('f', true, 1)], ['', false, true], 'a pick alone is no share');
  same([b.open('7', 2), b.open('8', 2)], ['share', ''], 'only the screen we are on');
  same([b.open('7', 1 + c.CopyBlock.BEAT), b.runs('f', true, 9000), b.open('7', 9001)], ['', true, 'share'], 'a page that says nothing any more');
  b.runs('f', false, 9100);
  same([b.open('7', 9101), b.runs('f', true, 9102)], ['', false], 'it ended, and needs a new pick');
  b.picked('f', whole, 0);
  same([b.runs('f', true, c.CopyBlock.BEGINS + 1), b.open('7', c.CopyBlock.BEGINS + 2)], [false, ''], 'too long after the pick');
  b.picked('f', { id: 'screen:1:0' }, 0); b.runs('f', true, 1);
  same(b.open('7', 2), 'share', 'which screen is not known');
  b.clear();
  same([b.open('7', 2), b.open('7', 2, true), b.open('7', 2)], ['', 'help', '']);
  b.setting(false);
  same(b.open('7', 2), 'setting');
  for (const x of [undefined, null, 0, 'false', true]) { b.setting(x); same(b.open('7', 2), '', String(x)); }
});

test('the server allowed copies: one missed answer keeps that, two in a row block again', () => {
  const b = new c.CopyBlock(), open = () => b.open('7', 0);
  same([b.said(undefined), open()], [false, '']);
  same([b.said(false), open()], [true, 'setting']);
  for (const x of [undefined, null, 'no', 0]) { same([b.said(x), open()], [false, 'setting'], 'one'); same([b.said(false), open()], [true, 'setting'], 'an answer in between'); }
  b.said(undefined);
  same([b.said(undefined), open()], [false, ''], 'two');
  same([b.said('no'), open()], [false, ''], 'and more');
  same([b.said(false), open()], [true, 'setting'], 'it answers again');
  b.said(undefined); b.clear();
  same([b.said(undefined), open()], [false, ''], 'a new page of the Desk in between counts for nothing');
  same([b.said(true), open()], [true, '']);
});

test('which page is the Desk with somebody in it', () => {
  const config = read({});
  for (const x of ['/app', '/', '/desk/x']) yes(c.isDeskPage(config, 'https://erp.example.com' + x), x);
  for (const x of ['/login', '/login/x', '/signed-out', '/logout', '/?cmd=web_logout', '/api/method/finish_logout', '/outpost.goauthentik.io/sign_out']) not(c.isDeskPage(config, 'https://erp.example.com' + x), x);
  not(c.isDeskPage(config, 'https://sso.example.com/app') || c.isDeskPage(config, 'about:blank'));
  yes(c.keepsThings(config, 'https://erp.example.com/app'));
  for (const x of ['https://erp.example.com/login', 'https://sso.example.com/x', 'https://other.example.org/', 'about:blank']) not(c.keepsThings(config, x), x);
});

test('the boxes of a view, moved down: whole pixels, never smaller than the page', () => {
  same(c.moveBoxes([[10, 20, 100, 50]], 66), [[10, 86, 100, 50]]);
  same(c.moveBoxes([[10, 20, 100, 50]], 82.5), [[10, 102, 100, 51]]);      // 66 at 125 %
  same(c.moveBoxes([[0, 1, 5, 5], [0, 3, 5, 5]], 27.5), [[0, 28, 5, 6], [0, 30, 5, 6]]);
});

test("the Desk's page during a view: covered while it may leave, closed when it has", () => {
  const w = new c.DeskWatch(), now = () => [w.covered, w.gone];
  w.begins();
  same(now(), [false, false]);
  w.goes();
  same(now(), [true, false]);
  w.answered();      // the old page still answers: it is leaving all the same
  yes(w.covered);
  w.stays();      // a download
  same(now(), [false, false]);
  w.goes();
  yes(w.left());
  not(w.left(), 'once');
  w.stays();
  w.answered();
  same(now(), [true, true]);
  w.begins();
  // The engine calls it slow: covered, and no end.
  w.slow();
  same(now(), [true, false]);
  w.answered();
  not(w.covered);
  // A page that does not answer.
  same(w.tick(0), 'ask');
  same(w.tick(1000), '');
  not(w.covered);
  same(w.tick(2000), '');
  yes(w.covered);
  w.answered();
  not(w.covered);
  same(w.tick(3000), 'ask');
  same(w.tick(32999), '');
  same(w.tick(33000), 'gone');
  yes(w.left());
  same(w.tick(34000), '');
});

test('the sign-in service learns which program asks, at its own host only', () => {
  assert.deepEqual(c.clientCookie({ sign_in_site: 'https://sso.example.com' }), { url: 'https://sso.example.com/', name: 'unformat_client', value: 'desktop', secure: true, httpOnly: true, sameSite: 'lax' });      // no domain: not for the hosts beside it
  assert.equal(c.clientCookie({ sign_in_site: '' }), null);
  const outside = fs.readFileSync(path.join(__dirname, '../../src/outside.js'), 'utf8');
  assert.ok(!/clientCookie|CLIENT_COOKIE|unformat_client|cookies\.set/.test(outside), 'never in the outside websites');
});

test('the outside window: the answer to a question, the name over it, and what its page may say', () => {
  const said = (name, ...a) => c.parseDeskCall(name, a), page = (...a) => c.parsePageCall('web', 'act', a);
  assert.deepEqual(said('web.answered', 'a-1', 'sent'), { what: 'web.answered', id: 'a-1', state: 'sent' });
  for (const bad of [['a-1', 'open'], ['', 'sent'], ['a-1'], [1, 'sent']]) assert.equal(said('web.answered', ...bad), null);
  assert.deepEqual(said('web.mark', { name: 'A. Person', strength: 2, now: 1700000000, more: 1 }), { what: 'web.mark', mark: { name: 'A. Person', strength: 2, now: 1700000000 } });
  assert.deepEqual(said('web.mark', null), { what: 'web.mark', mark: null });
  for (const bad of [{}, { name: ' ', strength: 2, now: 1 }, { name: 'x', strength: 4, now: 1 }, { name: 'x', strength: 1, now: 'now' }, 'x', undefined]) assert.equal(said('web.mark', bad), null);
  assert.ok(page('new_tab') && page('ask_cancel') && page('go', 'example.org').id === 'example.org' && page('ask', 'why') && page('show_site', 'new.1'));
  assert.equal(page('go'), null);
  assert.equal(c.parsePageCall('mark', 'act', ['new_tab']), null);
  assert.equal(c.nameText('A. Person', new Date(2026, 11, 27, 9, 5).getTime()), 'A. Person \u00b7 27 Dec 2026 \u00b7 09:05');
});

test('no website without the name over it, for at most 10 seconds', () => {
  const x = (more = {}) => ({ said: true, wanted: true, drawn: false, ours: true, ...more }), n = new c.NameCover();
  same([n.look(0, x({ said: false })), n.look(9999, x({ said: false })), n.look(10000, x({ said: false })), n.look(10001, x({ said: false }))], ['', '', 'silent', 'open']);
  n.clear();
  same([n.look(20000, x({ said: false })), n.look(20001, x({ wanted: false }))], ['', 'open']);
  same([n.look(30000, x()), n.look(30500, x({ drawn: true })), n.look(50000, x()), n.look(59999, x()), n.look(60000, x()), n.look(60001, x())], ['', 'open', '', '', 'missing', 'open']);
  same([n.look(61000, x({ drawn: true })), n.look(62000, x())], ['open', ''], 'one that comes back late counts again');
  same([n.look(63000, x({ ours: false })), n.look(99000, x({ ours: false })), n.look(99001, x())], ['', '', ''], 'the time does not run while another program is in front');
  n.rest();
  same([n.look(200000, x()), n.look(210000, x())], ['', 'missing']);
});

test('the colours: only a name from the list, and the page has them before it is drawn', () => {
  const k = require('../../src/colours.js'), html = '<!doctype html>\n<html lang="en">';
  same(c.parseDeskCall('look', ['ocean', true]), { what: 'look', colour: 'ocean', dark: true });
  for (const bad of [['ocean'], [1, true], ['x'.repeat(21), true], ['ocean', 'dark']]) same(c.parseDeskCall('look', bad), null);
  for (const odd of ['', 'Ocean', '__proto__', 'constructor', undefined, '"><script>']) {
    same([k.known(odd), k.themed(html, { colour: odd, dark: false })], ['unformat', '<!doctype html>\n<html lang="en" data-colour="unformat" data-theme="light">']);
    same(k.deskColours(odd, true), k.DESK_COLOURS.unformat.dark);
  }
  same(k.themed(html, { colour: 'plum', dark: true }), '<!doctype html>\n<html lang="en" data-colour="plum" data-theme="dark">');
  const pages = path.join(__dirname, '../../pages');
  for (const f of fs.readdirSync(pages).filter(f => f.endsWith('.html') && f !== 'mark.html')) {
    const s = fs.readFileSync(path.join(pages, f), 'utf8');
    yes(s.includes('<html lang="en">') && s.indexOf('href="colours.css"') > 0 && s.indexOf('href="colours.css"') < s.search(/href="(?:pages|web)\.css"/), f);
  }
});

test('a popup of the Desk: arrows and Enter are words until Ctrl is let go', () => {
  const s = new c.Switching();
  for (const word of ['commands', 'home']) { s.begins(word); not(s.on); }
  assert.equal(s.word('Enter'), '');
  for (const word of ['app-next', 'app-previous', 'tab-next', 'tab-previous']) {
    s.begins(word);
    same(['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Enter', 'a', 'Escape', 'Tab', 'constructor'].map(k => s.word(k)), ['left', 'right', 'up', 'down', 'enter', '', '', '', '']);
    same([s.word('ArrowLeft'), s.on], ['', true], 'Enter was the last one, until the next such key');
    s.begins(word);
    assert.equal(s.word('ArrowLeft'), 'left');
    same([s.ends(), s.ends(), s.word('ArrowLeft')], [true, false, '']);
  }
});

test('Esc twice', () => {
  const e = new c.EscapeTwice();
  same([e.press(0, []), e.press(2000, []), e.press(2100, []), e.press(4101, []), e.press(4200, [])], [false, true, false, false, true], 'a third one is a first again');
  e.clear();
  same([e.press(0, ['page']), e.said('page', false, 0), e.press(300, ['page']), e.said('page', false, 300)], [false, false, false, true]);
  same([e.press(1000, ['page', 'desk']), e.said('desk', false), e.said('page', false, 1000), e.press(1300, ['page', 'desk']), e.said('page', false, 1300), e.said('desk', false)], [false, false, false, false, false, true]);
  same([e.press(5000, ['page']), e.said('page', true, 5000), e.press(5300, ['page']), e.said('page', false, 5300)], [false, false, false, false], 'the first one closed something');
  same([e.press(5600, ['page']), e.said('page', true, 5600), e.press(5700, ['page']), e.said('page', false, 5700)], [false, false, false, false], 'so did the second');
  e.clear();
  same([e.press(0, ['page']), e.press(300, ['page']), e.said('page', false, 300)], [false, false, false], 'nobody knows about the first: it counts as used');
  e.clear();
  same([e.press(0, ['page']), e.said('page', false, 0), e.press(500, ['page']), e.said('page', false, 0)], [false, false, false, false], 'an answer to the one before');
  e.clear();
  same([e.press(0, ['page', 'desk']), e.said('page', false, 0), e.press(300, ['page', 'desk']), e.said('page', false, 300)], [false, false, false, false], 'a Desk that says nothing');
  e.clear();
  same([e.press(9000, ['page']), e.said('page', false, 8800), e.press(9380, ['page']), e.said('page', false, 9260)], [false, false, false, true], 'we were busy and heard of both keys late');
  e.clear(20000);
  same([e.press(20300, ['page']), e.said('page', false, 20000), e.press(20600, []), e.press(20900, [])], [false, false, false, true], 'an answer to one that did not count is none to the next');
  for (const p of ['unsaved', 'support-ask', 'pick', 'web', 'find', 'support-bar']) not(c.COVERS.includes(p));
  for (const p of c.COVERS) yes(c.isPage(p), p);
});

test('the words for the popups over the outside window', () => {
  const said = (name, ...a) => c.parseDeskCall(name, a);
  same(said('web.over', 3, true), { what: 'web.over', n: 3, on: true });
  same(said('web.tab', 'new.1'), { what: 'web.tab', id: 'new.1' });
  same([said('putAway'), said('escaped', false)], [{ what: 'putAway' }, { what: 'escaped', used: false }]);
  for (const bad of [['web.over', true], ['web.over', 0, true], ['web.over', 1, 1], ['web.tab'], ['web.tab', ''], ['web.tab', 'a b'], ['web.tab', '../x'], ['web.tab', 5], ['escaped'], ['escaped', 1], ['putAway', 1]]) assert.equal(said(...bad), null, bad.join());
});

test('the name on the screen has no mail address in it', () => {
  const at = new Date(2026, 11, 28, 11, 38).getTime(), end = ' \u00b7 28 Dec 2026 \u00b7 11:38';
  same(['A. Person (a.person@example.com)', 'A. Person (Accounts)', 'A. Person', '(a@example.com)'].map(n => c.nameText(n, at)), ['A. Person' + end, 'A. Person (Accounts)' + end, 'A. Person' + end, '(a@example.com)' + end]);
});

test('no value of a class takes the name of one of its methods', () => {
  for (const file of ['app.js', 'files.js', 'node.js', 'outside.js', 'rights.js']) {      // one class in each
    const text = fs.readFileSync(path.join(__dirname, '../../src', file), 'utf8');
    const methods = new Set([...text.matchAll(/^  (?:async |get )?([A-Za-z_]\w*)\([^\n]*\) \{/gm)].map(m => m[1])), values = new Set([...text.matchAll(/\bthis\.(\w+) = /g)].map(m => m[1]));
    if (file === 'app.js') {      // what main.js hands over becomes values too
      const given = /new App\(\{ (.*) \}\)/.exec(fs.readFileSync(path.join(__dirname, '../../src/main.js'), 'utf8'))[1].replace(/\([^)]*\)/g, '').split(',').map(x => x.split(':')[0].trim());
      yes(given.includes('config') && given.includes('faults'), String(given));
      given.forEach(name => values.add(name));
    }
    yes(methods.size > 1, file);
    same([...values].filter(v => methods.has(v)), [], file);
  }
});

test('how the updater ended: a cause only for the numbers that name one', () => {
  same([10, 11, 12, 13, 14].map(c.updateWord), ['disk', 'network', 'damaged', 'open', 'busy']);
  same([-1, 0, 1, 2, 3, 9, 15, undefined].map(c.updateWord), Array(8).fill('failed'));
  for (const code of [10, 11, 12, 13, 14, -1]) assert.match(c.UPDATE_TEXTS[c.updateWord(code)], /\.$/);
});
