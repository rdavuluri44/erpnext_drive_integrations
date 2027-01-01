// The pages in a real browser without a window: node --test integrations/desktop-client/app/pages/tests/pages.test.mjs
// Needs Chrome or Edge (CHROME=path for another one). No packages. Written with AI assistance (Claude).
import {test, before, after} from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createServer} from 'node:http';
import {existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import colours from '../../src/colours.js';

const pages = fileURLToPath(new URL('..', import.meta.url));
const chrome = [process.env.CHROME, 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', '/usr/bin/google-chrome', '/usr/bin/chromium']
  .find((p) => p && existsSync(p));
const types = {html: 'text/html', js: 'text/javascript', css: 'text/css', svg: 'image/svg+xml'};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let server, base, browser, profile, socket, next = 0, asked = [];
const waiting = new Map(), problems = [];

const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
  waiting.set(++next, {resolve, reject});
  socket.send(JSON.stringify({id: next, method, params, sessionId}));
});

before(async () => {
  assert.ok(chrome, 'no Chrome or Edge found; set CHROME');
  server = createServer((q, r) => {
    asked.push(q.url);
    const name = q.url.slice(1).split('?')[0], theme = new URL(q.url, 'http://x').searchParams;
    if (!readdirSync(pages).includes(name) || !types[name.split('.').pop()]) { r.writeHead(404).end(); return; }
    r.writeHead(200, {'content-type': types[name.split('.').pop()]}).end(name.endsWith('.html') ? colours.themed(readFileSync(join(pages, name), 'utf8'), {colour: theme.get('colour'), dark: theme.get('dark') === 'true'}) : readFileSync(join(pages, name)));
  });
  await new Promise((r) => server.listen(0, '127.0.0.1', r));
  base = `http://127.0.0.1:${server.address().port}/`;
  profile = mkdtempSync(join(tmpdir(), 'wc-pages-'));
  browser = spawn(chrome, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run',
    '--disable-gpu', '--disable-extensions', '--disable-background-networking', 'about:blank'], {stdio: ['ignore', 'ignore', 'pipe']});
  const address = await new Promise((resolve, reject) => {
    let out = '';
    browser.stderr.on('data', (d) => { out += d; const m = out.match(/listening on (ws:\S+)/); if (m) resolve(m[1]); });
    browser.on('exit', () => reject(new Error('the browser ended')));
  });
  socket = new WebSocket(address);
  await new Promise((r) => socket.addEventListener('open', r));
  socket.addEventListener('message', (e) => {
    const m = JSON.parse(e.data);
    if (m.id) { const w = waiting.get(m.id); waiting.delete(m.id); m.error ? w.reject(new Error(m.error.message)) : w.resolve(m.result); }
    else if (m.method === 'Runtime.exceptionThrown') problems.push(m.params.exceptionDetails.text);
    else if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') problems.push(m.params.entry.text);
  });
});
after(async () => {
  await send('Browser.close').catch(() => {});
  await new Promise((r) => (browser.exitCode === null ? browser.once('exit', r) : r()));
  server.close();
  rmSync(profile, {recursive: true, force: true, maxRetries: 10, retryDelay: 200});
});

async function open(name, state, {width = 1920, height = 1080, dark = false, colour = 'unformat'} = {}) {
  const {targetId} = await send('Target.createTarget', {url: 'about:blank'});
  const {sessionId} = await send('Target.attachToTarget', {targetId, flatten: true});
  const s = (m, p) => send(m, p, sessionId);
  await Promise.all([s('Runtime.enable'), s('Log.enable'), s('Page.enable')]);
  await s('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: false});
  await s('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: dark ? 'dark' : 'light'}]});
  await s('Page.addScriptToEvaluateOnNewDocument', {source: `window.said=[];let st=${JSON.stringify(state)},fn=[];
    window.wcPage=Object.freeze({state:()=>st,on:(e,f)=>{if(e==='state')fn.push(f)},act:(n,id)=>said.push(id===undefined?n:n+' '+id)});
    window.tell=n=>{st=n;fn.forEach(f=>f(st))}`});
  await s('Page.navigate', {url: `${base}${name}.html?colour=${colour}&dark=${dark}`});
  const run = async (expression) => {
    const r = await s('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
    assert.ok(!r.exceptionDetails, r.exceptionDetails && r.exceptionDetails.text);
    return r.result.value;
  };
  for (let i = 0; i < 100 && !(await run(`location.href!=='about:blank'&&document.readyState==='complete'`)); i++) await wait(30);
  await run('new Promise(r=>requestAnimationFrame(()=>setTimeout(r,30)))');
  return {run, s, texts: () => run(`document.body.innerText.replace(/\\s*\\n+\\s*/g,'\\n').trim()`),
    async key(key, code) {
      const p = {key, code: key, windowsVirtualKeyCode: code, text: key === 'Enter' ? '\r' : undefined};
      await s('Input.dispatchKeyEvent', {type: 'keyDown', ...p});
      await s('Input.dispatchKeyEvent', {type: 'keyUp', ...p});
    },
    async click(label) {
      const [x, y] = await run(`(()=>{const r=[...document.querySelectorAll('button')].find(b=>b.innerText===${JSON.stringify(label)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
      for (const type of ['mousePressed', 'mouseReleased']) await s('Input.dispatchMouseEvent', {type, x, y, button: 'left', clickCount: 1});
    },
    async picture(file) { writeFileSync(file, Buffer.from((await s('Page.captureScreenshot')).data, 'base64')); },
    close: () => send('Target.closeTarget', {targetId})};
}

const WAITS = 1300;     // longer than Allow waits
const STRIPS = ['support-bar', 'download', 'find', 'rights'];
const LAST = 'No connection. This is the last copy.';
// page, state, the exact text shown, the buttons and what each one says to the app
const table = [
  ['start', {}, 'Starting', {}],
  ['approval', {code: 'ABCD-1234'}, "This PC needs an administrator's approval\nGive this code to an administrator:\nABCD-1234\nThis page goes on by itself once it is approved.", {}],
  ['signin-failed', {}, 'The sign-in could not be finished and was ended. Sign in again.\nSign in again', {'Sign in again': 'sign_in'}],
  ['no-bluetooth', {code: 'off'}, 'Bluetooth is off. Turn it on to sign in with your phone.\nOpen Bluetooth settings', {'Open Bluetooth settings': 'bluetooth_settings'}],
  ['no-bluetooth', {code: 'none'}, 'Phone sign-in is not available on this PC right now. Ask your administrator.', {}],
  ['phone', {code: 'rest', hears: true}, 'Initiate login on your phone\nShow QR', {'Show QR': 'qr'}],
  ['phone', {code: 'rest', hears: true, quiet: true}, 'Initiate login on your phone\nShow QR', {'Initiate login on your phone': 'press', 'Show QR': 'qr'}],
  ['phone', {code: 'rest', hears: false, quiet: true}, 'Show QR', {'Show QR': 'qr'}],
  ['phone', {code: 'rest', hears: false}, 'Show QR', {'Show QR': 'qr'}],
  ['phone', {code: 'type', hears: true, id: 'aabbccddeeff0011', left: 15}, 'Initiate login on your phone\nShow QR', {'Show QR': 'qr'}],
  ['phone', {code: 'busy', hears: true, id: 'aabbccddeeff0011', left: 9}, 'Initiate login on your phone', {}],
  ['phone', {code: 'wrong', hears: true}, 'Initiate login on your phone\nWrong code. Start again on your phone.\nShow QR', {'Show QR': 'qr'}],
  ['phone', {code: 'failed', hears: true}, 'Initiate login on your phone\nNot signed in. Start again on your phone.\nShow QR', {'Show QR': 'qr'}],
  ['offline', {}, 'No connection. Trying again by itself.', {}],
  ['offline', {items: {inbox: [{title: 'Leave: two days', detail: 'Yesterday'}, '<img src=x onerror=said.push(1)>', 7, null], tasks: ['Call back']}},
    `${LAST} Deciding needs a connection.\nLeave: two days\nYesterday\n<img src=x onerror=said.push(1)>\n${LAST} Changing a task needs a connection.\nCall back`, {}],
  ['offline', {items: {inbox: [], tasks: ['Call back']}}, `${LAST} Changing a task needs a connection.\nCall back`, {}],
  ['too-old', {}, 'This version is too old. Update it to go on.\nUpdate now', {'Update now': 'update_now'}],
  ['too-old', {code: 'failed'}, 'This version is too old. Update it to go on.\nIt did not work. Nothing was changed.\nTry again', {'Try again': 'retry'}],
  ...[['disk', 'The disk is full. Nothing was changed.'], ['network', 'No connection. Nothing was changed.'], ['damaged', 'The file is damaged. Nothing was changed.'],
    ['open', 'The program is still open. Restart the PC.'], ['busy', 'An update is running. Try again in a minute.']]
    .map(([code, text]) => ['too-old', {code}, `This version is too old. Update it to go on.\n${text}\nTry again`, {'Try again': 'retry'}]),
  ['not-set-up', {}, 'This program is not set up on this PC. Ask your administrator.\nClose', {Close: 'close'}],
  ['support-ask', {name: 'A. Person'}, 'A. Person wants to help you and asks to see this window. Nothing is shown unless you allow it. You can end it at any time.\nAllow\nDecline', {Allow: 'allow', Decline: 'decline'}],
  ['support-bar', {name: 'A. Person'}, 'A. Person is seeing this window.\nEnd now', {'End now': 'end_support'}],
  ['support-bar', {name: 'A. Person', code: 'covered'}, "A. Person can't see this page.\nEnd now", {'End now': 'end_support'}],
  ['rights', {}, 'Full rights for a short time\nEnd full rights now', {'End full rights now': 'end_rights'}],
  ['rights', {code: 'time', left: '29:05'}, 'Full rights for a short time\nTime left: 29:05\nEnd full rights now', {'End full rights now': 'end_rights'}],
  ['download', {code: 'failed'}, 'The file was not downloaded. Try again.\nClose', {Close: 'close'}],
  ['download', {code: 'blocked'}, 'This file was blocked. It is not from one of our sites.\nClose', {Close: 'close'}],
  ['paused', {product: 'ERP Desktop'}, 'ERP Desktop is paused for a security update. Use your phone for now.\nClose', {Close: 'close'}],
  ['silent', {}, "The Desk isn't answering.\nWhat isn't saved will be lost.\nWait\nLoad again", {Wait: 'wait', 'Load again': 'load_again'}],
  ['unsaved', {items: ['Document', 'Sheet']}, 'You have unsaved work in Document, Sheet. If you close now, it will be lost.\nKeep working\nClose anyway', {'Keep working': 'keep_working', 'Close anyway': 'close_anyway'}],
  ['unsaved', {items: ['Mail', 'Document'], until: '14:30', product: 'ERP Desktop'}, 'ERP Desktop will pause for a security update at 14:30. Save your work in Mail, Document before then, or it will be lost.\nKeep working\nClose anyway', {'Keep working': 'keep_working', 'Close anyway': 'close_anyway'}],
];

test('every situation shows the agreed text, and each button says its own word', async () => {
  for (const [name, state, text, buttons] of table) {
    const p = await open(name, state, STRIPS.includes(name) ? {height: 44} : {});
    assert.equal(await p.texts(), text, name);
    assert.deepEqual(await p.run(`[...document.querySelectorAll('button')].filter(b=>b.offsetParent).map(b=>b.innerText)`), Object.keys(buttons), name);
    for (const [label, word] of Object.entries(buttons)) {
      const late = word === 'allow' || word === 'load_again';
      if (late) { await p.run(`tell(wcPage.state())`); await wait(WAITS); }
      await p.run(late ? 'said.length=0' : `said.length=0;tell(wcPage.state())`);
      await p.run(`[...document.querySelectorAll('button')].forEach(b=>b.click())`);
      assert.deepEqual(await p.run('said'), [], `${name}: a script's click must not count`);
      await p.click(label);
      await p.click(label);
      assert.deepEqual(await p.run('said'), [word], `${name}: one press, one word`);
    }
    if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, `${name}-${state.code || (state.items ? 'items' : 'plain')}.png`));
    await p.close();
  }
});

test('nothing sticks out, light and dark, on a small and a large screen', async () => {
  const long = 'A very long name '.repeat(6);
  for (const [name, state] of table) for (const size of [{width: 1024, height: 700}, {width: 2560, height: 1440, dark: true}]) {
    const p = await open(name, {...state, ...(state.name && {name: long})}, STRIPS.includes(name) ? {...size, height: 44} : size);
    const box = await p.run(`(()=>{const d=document.documentElement;return {w:d.scrollWidth-d.clientWidth,h:d.scrollHeight-d.clientHeight}})()`);
    assert.ok(box.w <= 0, `${name} is ${box.w} px too wide`);
    if (name !== 'offline') assert.ok(box.h <= 0, `${name} is ${box.h} px too high at ${size.width}`);
    if (process.env.PICTURES && size.dark) await p.picture(join(process.env.PICTURES, `${name}-dark.png`));
    await p.close();
  }
});

test('"Load again" takes no click in the first second, nor one that began there; "Wait" does at once', async () => {
  const p = await open('silent', {}), begin = () => p.run('said.length=0;tell(wcPage.state());new Promise(r=>requestAnimationFrame(()=>setTimeout(r,50)))');
  await begin();
  await wait(400);
  await p.click('Load again');
  assert.deepEqual(await p.run('said'), [], 'at half a second');
  await wait(800);
  assert.deepEqual(await p.run('said'), [], 'and it is not kept');
  await p.click('Load again');
  await p.click('Load again');
  assert.deepEqual(await p.run('said'), ['load_again'], 'after the second, once');
  await begin();
  const [x, y] = await p.run(`(()=>{const r=document.querySelector('[data-act=load_again]').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
  await p.s('Input.dispatchMouseEvent', {type: 'mousePressed', x, y, button: 'left', clickCount: 1});
  await wait(WAITS);
  await p.s('Input.dispatchMouseEvent', {type: 'mouseReleased', x, y, button: 'left', clickCount: 1});
  assert.deepEqual(await p.run('said'), [], 'pressed too early, released later');
  await begin();
  await wait(100);
  await p.click('Wait');
  assert.deepEqual(await p.run('said'), ['wait']);
  await p.close();
});

test('a press on the line does not hold back Show QR', async () => {
  const p = await open('phone', {code: 'rest', hears: true, quiet: true}, {width: 380, height: 260});
  const click = async (text) => {
    const [x, y] = await p.run(`(()=>{const r=[...document.querySelectorAll('button')].find(b=>b.textContent.trim()===${JSON.stringify(text)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
    for (const type of ['mousePressed', 'mouseReleased']) await p.s('Input.dispatchMouseEvent', {type, x, y, button: 'left', clickCount: 1});
  };
  await click('Initiate login on your phone');
  await click('Initiate login on your phone');
  await click('Show QR');
  await click('Show QR');
  assert.deepEqual(await p.run('said'), ['press', 'qr']);
  await p.run(`tell({code: 'rest', hears: true, quiet: false})`);
  const [x, y] = await p.run(`(()=>{const r=document.getElementById('line').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
  for (const type of ['mousePressed', 'mouseReleased']) await p.s('Input.dispatchMouseEvent', {type, x, y, button: 'left', clickCount: 1});
  assert.deepEqual(await p.run(`[said.length, document.getElementById('line').tabIndex]`), [2, -1], 'plain text at any other time');
  await p.run(`tell({code: 'rest', hears: true, quiet: true})`);
  await p.key('Tab', 9);
  assert.equal(await p.run('document.activeElement.id'), 'again');
  await p.key('Enter', 13);
  assert.deepEqual(await p.run('said'), ['press', 'qr', 'press'], 'by the keyboard too');
  await p.close();
});

test('the two characters from the phone: the second one sends, once, and only those a code can have', async () => {
  const at = {code: 'type', hears: true, id: 'aabbccddeeff0011', left: 15}, size = {width: 380, height: 260};
  const p = await open('phone', at, size), type = async (t) => { for (const c of t) await p.s('Input.insertText', {text: c}); };
  assert.equal(await p.run(`document.activeElement.id`), 'field', 'the keyboard is there at once');
  const bar = () => p.run(`document.querySelector('#time div').getBoundingClientRect().width`), before = await bar();
  await wait(500);
  assert.ok(await bar() < before, 'the time runs');
  await type('ol1i0 k');
  assert.deepEqual(await p.run('said'), []);
  await type('7x');
  assert.deepEqual(await p.run('said'), ['typed K7']);
  await p.run(`tell(${JSON.stringify({...at, code: 'busy'})})`);
  assert.deepEqual(await p.run(`[field.readOnly, field.value]`), [true, 'K7']);
  await p.run(`tell(${JSON.stringify({...at, id: '1111111111111111'})})`);
  assert.deepEqual(await p.run(`[field.readOnly, field.value]`), [false, ''], 'another start');
  await p.run(`field.value='K7';field.dispatchEvent(new Event('input'))`);
  assert.deepEqual(await p.run('said'), ['typed K7'], 'a script types nothing');
  await p.run(`tell({code: 'rest', hears: true})`);
  assert.deepEqual(await p.run(`[field.offsetParent === null, field.value]`), [true, '']);
  for (const code of ['rest', 'type', 'busy', 'wrong', 'failed']) {
    await p.run(`tell(${JSON.stringify({...at, code})})`);
    const box = await p.run(`(()=>{const d=document.documentElement;return [d.scrollWidth-d.clientWidth,d.scrollHeight-d.clientHeight]})()`);
    assert.ok(box[0] <= 0 && box[1] <= 0, `${code} does not fit its place: ${box}`);
    if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, `phone-${code}-small.png`));
  }
  await p.close();
});

test('the keyboard: Enter on the safe choice; an unasked Enter never allows support', async () => {
  const unsaved = await open('unsaved', {items: ['Document']});
  await unsaved.key('Enter', 13);
  assert.deepEqual(await unsaved.run('said'), ['keep_working']);
  await unsaved.close();
  const again = await open('unsaved', {items: ['Document']});
  await again.key('Escape', 27);
  assert.deepEqual(await again.run('said'), ['keep_working']);
  await again.close();
  const ask = await open('support-ask', {name: 'A'});
  await ask.key('Enter', 13);
  assert.deepEqual(await ask.run('said'), []);
  await wait(WAITS);
  await ask.key('Tab', 9);
  await ask.key('Enter', 13);
  assert.deepEqual(await ask.run('said'), ['allow']);
  await ask.close();
});

test('Allow does nothing for the first second after the question appears or changes; Decline always works', async () => {
  const p = await open('support-ask', {name: 'A', id: '1'});
  const begin = () => p.run(`said.length=0;tell({name:'B',id:'2'})`);
  await begin();
  for (let i = 0; i < 5; i++) { await p.click('Allow'); await wait(80); }
  assert.deepEqual(await p.run('said'), [], 'the mouse');
  await begin();
  await p.run(`document.querySelector('[data-act=allow]').focus()`);
  await p.key('Enter', 13);
  await p.key(' ', 32);
  assert.deepEqual(await p.run('said'), [], 'the keyboard');
  await begin();
  const [x, y] = await p.run(`(()=>{const r=document.querySelector('[data-act=allow]').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
  await p.s('Input.dispatchMouseEvent', {type: 'mousePressed', x, y, button: 'left', clickCount: 1});
  await wait(WAITS);
  await p.s('Input.dispatchMouseEvent', {type: 'mouseReleased', x, y, button: 'left', clickCount: 1});
  assert.deepEqual(await p.run('said'), [], 'pressed too early, released later');
  await p.click('Allow');
  assert.deepEqual(await p.run('said'), ['allow'], 'after the second');
  await begin();
  await p.click('Decline');
  assert.deepEqual(await p.run('said'), ['decline']);
  await p.close();
});

test('a new state changes the page: the update runs, fails and can be tried again', async () => {
  const p = await open('too-old', {});
  await p.run(`tell({code:'working'})`);
  await wait(50);
  await p.click('Update now');
  assert.deepEqual(await p.run('said'), []);
  await p.run(`tell({code:'failed'})`);
  await wait(50);
  await p.click('Try again');
  assert.deepEqual(await p.run('said'), ['retry']);
  await p.close();
});

test('the start page says after 8 seconds that it waits for the network', async () => {
  const p = await open('start', {});
  await wait(6500);
  assert.equal(await p.texts(), 'Starting');
  await wait(2500);
  assert.equal(await p.texts(), 'Waiting for the network');
  await p.close();
});

test('a new tab and the question for a site that is not on the list', async () => {
  const HINT = 'Type or paste a website address', tab = [{id: 'new.1', name: '', n: 1}];
  const p = await open('web', {active: 'new.1', tabs: tab, sites: [], page: {n: 1, kind: 'new', address: '', wrong: 0}});
  if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, 'web-new-tab.png'));
  assert.deepEqual(await p.run(`(()=>{const i=document.querySelector('#own input');return [i.placeholder,i.getAttribute('aria-label'),i.autocomplete,document.activeElement===i]})()`), [HINT, HINT, 'off', true]);
  assert.deepEqual(await p.run(`(()=>{const t=document.querySelector('[data-site]'),n=document.getElementById('new');return [t.querySelector('.name').textContent,t.title,t.getAttribute('aria-label'),n.title,n.getAttribute('aria-label')]})()`), Array(5).fill('New tab'));
  await p.s('Input.insertText', {text: ' other.example.org/x '});
  await p.run(`tell({...wcPage.state(),tabs:[]})`);
  await p.key('Enter', 13);
  assert.deepEqual(await p.run('said'), ['go other.example.org/x'], 'what was typed stays when only the tabs change');
  await p.run(`said.length=0;tell({...wcPage.state(),page:{n:1,kind:'new',address:'',wrong:1}})`);
  const under = () => p.run(`[document.querySelector('#own .said').textContent,document.querySelector('#own input').value.trim()]`), NOT = 'This is not a website address. Check it and try again.';
  assert.deepEqual(await under(), [NOT, 'other.example.org/x'], 'what was typed stays');
  assert.equal(await p.run(`document.querySelector('#own input').getAttribute('aria-invalid')`), 'true');
  await p.s('Input.insertText', {text: 'cheap <b>flights</b>'});
  await p.run(`tell({...wcPage.state(),tabs:[]})`);
  assert.deepEqual(await under(), ['', 'cheap <b>flights</b>'], 'the line goes when the person types again, and does not come back by itself');
  await p.run(`tell({...wcPage.state(),page:{n:1,kind:'new',address:'',wrong:2}})`);
  assert.deepEqual(await under(), [NOT, 'cheap <b>flights</b>']);
  const [x, y] = await p.run(`(()=>{const r=document.getElementById('new').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
  for (const type of ['mousePressed', 'mouseReleased']) await p.s('Input.dispatchMouseEvent', {type, x, y, button: 'left', clickCount: 1});
  await p.s('Input.insertText', {text: 'typed'});
  assert.deepEqual(await under(), ['', 'typed'], 'the + with its box there already: the keyboard goes back into it');
  assert.deepEqual(await p.run('said.splice(0)'), ['new_tab']);
  const url = 'https://other.example.org/<b>x</b>?id=7';
  const ask = async (state, n = 2, back = false) => { await p.run(`tell(${JSON.stringify({active: 'new.1', tabs: [{id: 'new.1', name: 'other.example.org', n}], sites: [], page: {n, kind: 'ask', url, state, back}})})`); await wait(50); };
  const own = () => p.run(`document.getElementById('own').innerText.replace(/\\s*\\n+\\s*/g,'\\n').trim()`);
  await ask('form');
  assert.equal(await own(), `This site is not on our list. Why do you need it?\n${url}\nAsk admin to allow\nCancel`);
  await p.click('Ask admin to allow');
  assert.deepEqual(await p.run('said'), [], 'not without a reason');
  await p.s('Input.insertText', {text: 'For the tender'});
  if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, 'web-ask.png'));
  await p.run(`document.querySelector('#own .ask').click()`);
  assert.deepEqual(await p.run('said'), [], "a script's click must not count");
  await p.click('Ask admin to allow');
  await p.click('Cancel');
  assert.deepEqual(await p.run('said'), ['ask For the tender', 'ask_cancel']);
  await ask('sending');
  assert.equal(await p.run(`document.querySelector('#own .ask').disabled`), true);
  await ask('failed');
  assert.match(await own(), /Could not send\. Nothing was sent\. Please try again\./);
  assert.equal(await p.run(`document.querySelector('#own .why').value`), 'For the tender', 'the reason is still there');
  await ask('unanswered');
  assert.match(await own(), /\nNo answer yet\. It may have been sent\. Ask again only if nobody answers\.\n/);
  assert.deepEqual(await p.run(`[document.querySelector('#own .why').value,document.querySelector('#own .why').disabled,document.querySelector('#own .ask').disabled]`), ['For the tender', false, false]);
  if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, 'web-no-answer.png'));
  for (const [state, text] of [['sent', 'Sent to your administrator.'], ['never', 'This site is not allowed.'], ['too_many', 'You have asked for many sites today. Try again tomorrow, or talk to your administrator.']]) {
    await ask(state);
    assert.equal(await own(), `${text}\n${url}`);
    await ask('form', 3);
    await ask(state, 3, true);
    assert.equal(await own(), `${text}\n${url}\nBack`, 'a website is behind it');
    await p.run('said.length=0');
    await p.click('Back');
    assert.deepEqual(await p.run('said'), ['ask_cancel']);
    if (process.env.PICTURES && state === 'sent') await p.picture(join(process.env.PICTURES, 'web-sent-back.png'));
    await ask('form', 4);
  }
  await p.run(`tell({active:'',tabs:[],sites:[]})`);
  assert.equal(await p.run(`document.documentElement.innerHTML.includes('example')`), false, 'nothing typed is left');
  await p.run(`tell({active:'bank',tabs:[{id:'bank',name:'Bank',n:0}],sites:[{id:'bank',name:'Bank'}],covered:true})`);
  assert.equal(await p.run(`document.getElementById('tiles').hidden`), true, 'a covered website: nothing in its place');
  await p.run('said.length=0');
  await p.click('+');
  assert.deepEqual(await p.run('said'), ['new_tab']);
  await p.close();
});

test('the name over the outside websites', async () => {
  const p = await open('mark', {name: 'A. <Person> \u00b7 27 Dec 2026 \u00b7 09:05', strength: 2});
  await wait(100);
  assert.deepEqual(await p.run('said'), ['drawn']);
  assert.match(await p.run(`decodeURIComponent(document.getElementById('mark').style.backgroundImage)`), /opacity="0\.13".*A\. &#60;Person&#62; \u00b7 27 Dec 2026/);
  assert.deepEqual(await p.run(`[document.body.innerText.trim(),getComputedStyle(document.body).backgroundColor]`), ['', 'rgba(0, 0, 0, 0)']);
  await p.close();
});

test('the outside websites: tabs and tiles, each by its own name', async () => {
  const p = await open('web', {active: 'bank', tabs: [{id: 'bank', name: 'Example Bank'}, {id: 'gst', name: '<b>GST</b>'}], sites: [{id: 'bank', name: 'Example Bank'}, {id: 'post', name: 'Post'}]});
  assert.deepEqual(await p.run(`[...document.querySelectorAll('.tab .name,.tname')].map(e=>e.textContent)`), ['Example Bank', '<b>GST</b>', 'Example Bank', 'Post']);
  assert.deepEqual(await p.run(`[...document.querySelectorAll('[aria-selected=true]')].map(e=>e.title)`), ['Example Bank']);
  const press = async (what, button = 'left') => {
    const [x, y] = await p.run(`(()=>{const r=document.querySelector(${JSON.stringify(what)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
    for (const type of ['mousePressed', 'mouseReleased']) await p.s('Input.dispatchMouseEvent', {type, x, y, button, clickCount: 1});
  };
  await press('[data-site=gst] .name');
  await press('[data-site=gst] .close');
  await press('[data-site=bank] .name', 'middle');
  await press('#home');
  await press('[data-open=post]');
  assert.deepEqual(await p.run('said'), ['show_site gst', 'close_site gst', 'close_site bank', 'show_site -', 'open_site post']);
  await p.run(`said.length=0;document.querySelector('[data-open=post]').click()`);
  assert.deepEqual(await p.run('said'), [], "a script's click must not count");
  await p.close();
});

test('back, forward and reload stand in the tab, grey where there is nothing to do', async () => {
  const t = (id, more) => ({id, name: 'Example ' + id, n: 0, back: true, forward: false, loading: false, reload: true, ...more}), state = {active: 'a', sites: [], tabs: [t('a'), t('b', {reload: false})]};
  const p = await open('web', state, {width: 1200, height: 600});
  assert.equal(await p.run('document.title'), 'Browser');
  assert.equal(await p.run(`document.querySelectorAll('h1').length`), 0);
  if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, 'web-tabs.png'));
  const seen = (id) => p.run(`[...document.querySelectorAll('[data-site=${id}] .way')].filter(b=>b.offsetParent).map(b=>[b.title,b.getAttribute('aria-label'),b.disabled])`);
  assert.deepEqual(await seen('a'), [['Back', 'Back', false], ['Forward', 'Forward', true], ['Reload', 'Reload', false]]);
  assert.deepEqual((await seen('b')).map((x) => x[2]), [false, true, true]);
  const press = async (what) => {
    const [x, y] = await p.run(`(()=>{const r=document.querySelector(${JSON.stringify(what)}).getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()`);
    await p.s('Input.dispatchMouseEvent', {type: 'mousePressed', x, y, button: 'left', clickCount: 1});
    await p.run(`tell({...wcPage.state(),tabs:wcPage.state().tabs.map(t=>({...t,loading:!t.loading}))})`);      // it says something new while the button is down
    await p.s('Input.dispatchMouseEvent', {type: 'mouseReleased', x, y, button: 'left', clickCount: 1});
  };
  for (const way of ['back', 'forward', 'reload']) await press(`[data-site=a] [data-way=${way}]`);
  await press('[data-site=b] [data-way=back]');
  await press('[data-site=b] .name');
  assert.deepEqual(await p.run('said'), ['back a', 'reload a', 'back b', 'show_site b']);
  assert.equal(await p.run(`document.querySelector('[data-site=b] .way.busy').title`), 'Reload');
  const order = await p.run(`['[data-way=back]','[data-way=forward]','[data-way=reload]','.name','.close'].map(s=>document.querySelector('[data-site=a] '+s).getBoundingClientRect().x)`);
  assert.deepEqual(order, [...order].sort((a, b) => a - b), 'the x is the last');
  const many = Array.from({length: 12}, (_, i) => t('n' + i));
  await p.run(`tell(${JSON.stringify({active: 'n3', sites: [], tabs: many})})`);
  if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, 'web-tabs-narrow.png'));
  assert.deepEqual([(await seen('n3')).length, (await seen('n4')).length], [3, 0], 'narrow tabs: only the one in front');
  assert.ok(await p.run(`[...document.querySelectorAll('.tab .close')].every(x=>x.offsetParent&&x.getBoundingClientRect().right<=x.closest('.tab').getBoundingClientRect().right)`));
  await p.close();
});

test('the find bar and the picture of what to share', async () => {
  const f = await open('find', {code: '1/3'}, {width: 340, height: 44});
  await f.s('Input.insertText', {text: 'two words'});
  await f.key('Enter', 13);
  await f.key('Escape', 27);
  assert.deepEqual(await f.run('said'), ['find two words', 'find_next two words', 'close']);
  await f.close();
  const p = await open('pick', {items: [{id: '0', title: 'Screen 1', picture: ''}, {id: '1', title: '<i>x</i>', picture: 'https://example.com/x.png'}]});
  assert.equal(await p.texts(), 'Screen 1\n<i>x</i>\nClose');
  assert.equal(await p.run(`document.querySelectorAll('img[src]').length`), 0);
  await p.click('<i>x</i>');
  await p.click('Close');
  assert.deepEqual(await p.run('said'), ['pick 1', 'close']);
  await p.close();
});

test('pages in every colour, light and dark', async () => {
  const rgb = (h) => `rgb(${[1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join(', ')})`;
  for (const name of ['web', 'paused']) for (const [colour, modes] of Object.entries(colours.DESK_COLOURS)) for (const dark of [false, true]) {
    const p = await open(name, name === 'web' ? {page: {n: 1, kind: 'ask', url: 'https://other.example.org/', state: 'form'}} : {product: 'X'}, {colour, dark, height: 600}), c = modes[dark ? 'dark' : 'light'];
    assert.equal(await p.run('getComputedStyle(document.body).backgroundColor'), rgb(c.canvas), `${name} ${colour} ${dark}`);
    if (name === 'web') assert.deepEqual(await p.run(`[getComputedStyle(document.getElementById('row')).backgroundColor,getComputedStyle(document.querySelector('.ask')).backgroundColor]`), [rgb(c.side), rgb(c.button)]);
    await p.close();
  }
});

test('a name whose picture cannot be drawn is not said to be there', async () => {
  const p = await open('mark', {name: 'A\ufffe', strength: 2});      // no character of an SVG: the engine refuses the picture
  await wait(500);
  assert.deepEqual(await p.run(`[said, document.getElementById('mark').style.backgroundImage]`), [[], '']);
  await p.run(`tell({name: 'A. Person', strength: 2})`);
  await wait(500);
  assert.deepEqual(await p.run('said'), ['drawn']);
  await p.run(`tell({name: 'B\ufffe', strength: 2})`);
  await wait(500);
  assert.deepEqual(await p.run(`[said.length, decodeURIComponent(document.getElementById('mark').style.backgroundImage).includes('A. Person')]`), [1, true], 'the one before stays');
  await p.close();
});

test('nothing from outside, and no error in any page', () => {
  const own = readdirSync(pages).filter((n) => /\.(html|css|js|svg)$/.test(n));
  for (const n of own.filter((n) => n.endsWith('.html'))) {
    const s = readFileSync(join(pages, n), 'utf8');
    assert.match(s, /http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'( data:)?; base-uri 'none'; form-action 'none'"/, n);
    assert.doesNotMatch(s, /https?:|<script>|<style|style="|\son\w+=/, n);
  }
  assert.deepEqual([...new Set(asked)].filter((u) => !own.includes(u.slice(1).split('?')[0]) && u !== '/favicon.ico'), []);
  assert.deepEqual(problems.filter((p) => !/favicon|404/.test(p)), []);
  const brand = fileURLToPath(new URL('../../../../../branding/unformat/logo.svg', import.meta.url));
  assert.equal(readFileSync(join(pages, 'logo.svg'), 'utf8'), readFileSync(brand, 'utf8'));
});

test('the name is drawn anew for another size of the window', async () => {
  const p = await open('mark', {name: 'A. Person With A Longer Name \u00b7 27 Dec 2026 \u00b7 09:05', strength: 1}, {width: 1280, height: 720});
  const now = () => p.run(`[decodeURIComponent(document.getElementById('mark').style.backgroundImage).split('<text').length, document.getElementById('mark').style.backgroundPosition]`);
  for (let i = 0; i < 50 && (await p.run('said')).length < 1; i++) await new Promise((d) => setTimeout(d, 50));
  const wide = await now();
  assert.deepEqual(wide, [19, '0px 0px']);
  await p.s('Emulation.setDeviceMetricsOverride', {width: 360, height: 640, deviceScaleFactor: 1, mobile: false});
  for (let i = 0; i < 50 && (await p.run('said')).length < 2; i++) await new Promise((d) => setTimeout(d, 50));
  assert.notDeepEqual(await now(), wide);
  // `drawn` is said when the new picture is there; the old one goes with the next pictures of the screen.
  for (let i = 0; i < 100 && (await p.run('document.querySelectorAll("#mark").length')) !== 1; i++) await new Promise((d) => setTimeout(d, 50));
  // The same picture again: nothing is drawn and nothing said.
  await p.run(`window.seen = 0; new MutationObserver((l) => { seen += l.length; }).observe(document.body, {childList: true, subtree: true, attributes: true}); dispatchEvent(new Event('resize')); 0`);
  await new Promise((d) => setTimeout(d, 300));
  assert.deepEqual(await p.run('[seen, said.length, document.querySelectorAll("#mark").length]'), [0, 2, 1]);
  // Another one: the old goes only when the new one is there.
  await p.run(`window.least = 9; new MutationObserver(() => { least = Math.min(least, [...document.querySelectorAll('#mark')].filter((e) => e.style.backgroundImage).length); }).observe(document.body, {childList: true, subtree: true, attributes: true}); tell({name: 'B. Person', strength: 1}); 0`);
  for (let i = 0; i < 50 && !(await p.run('seen > 1 && document.querySelectorAll("#mark").length === 1')); i++) await new Promise((d) => setTimeout(d, 50));
  assert.deepEqual(await p.run(`[least, said.length, document.querySelectorAll('#mark').length, decodeURIComponent(document.getElementById('mark').style.backgroundImage).includes('B. Person')]`), [1, 3, 1, true]);
  if (process.env.PICTURES) await p.picture(join(process.env.PICTURES, 'mark-narrow.png'));
  await p.close();
});
