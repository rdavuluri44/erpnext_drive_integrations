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
    const name = q.url.slice(1).split('?')[0];
    if (!readdirSync(pages).includes(name) || !types[name.split('.').pop()]) { r.writeHead(404).end(); return; }
    r.writeHead(200, {'content-type': types[name.split('.').pop()]}).end(readFileSync(join(pages, name)));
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

async function open(name, state, {width = 1920, height = 1080, dark = false} = {}) {
  const {targetId} = await send('Target.createTarget', {url: 'about:blank'});
  const {sessionId} = await send('Target.attachToTarget', {targetId, flatten: true});
  const s = (m, p) => send(m, p, sessionId);
  await Promise.all([s('Runtime.enable'), s('Log.enable'), s('Page.enable')]);
  await s('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: false});
  await s('Emulation.setEmulatedMedia', {features: [{name: 'prefers-color-scheme', value: dark ? 'dark' : 'light'}]});
  await s('Page.addScriptToEvaluateOnNewDocument', {source: `window.said=[];let st=${JSON.stringify(state)},fn=[];
    window.wcPage=Object.freeze({state:()=>st,on:(e,f)=>{if(e==='state')fn.push(f)},act:(n,id)=>said.push(id===undefined?n:n+' '+id)});
    window.tell=n=>{st=n;fn.forEach(f=>f(st))}`});
  await s('Page.navigate', {url: base + name + '.html'});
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
const STRIPS = ['support-bar', 'download', 'strip', 'find'];
const LAST = 'No connection. This is the last copy.';
// page, state, the exact text shown, the buttons and what each one says to the app
const table = [
  ['start', {}, 'Starting', {}],
  ['approval', {code: 'ABCD-1234'}, "This PC needs an administrator's approval\nGive this code to an administrator:\nABCD-1234\nThis page goes on by itself once it is approved.", {}],
  ['signin-failed', {}, 'The sign-in could not be finished and was ended. Sign in again.\nSign in again', {'Sign in again': 'sign_in'}],
  ['no-bluetooth', {code: 'off'}, 'Bluetooth is off. Turn it on to sign in with your phone.\nOpen Bluetooth settings', {'Open Bluetooth settings': 'bluetooth_settings'}],
  ['no-bluetooth', {code: 'none'}, 'Phone sign-in is not available on this PC right now. Ask your administrator.', {}],
  ['offline', {}, 'No connection. Trying again by itself.', {}],
  ['offline', {items: {inbox: [{title: 'Leave: two days', detail: 'Yesterday'}, '<img src=x onerror=said.push(1)>', 7, null], tasks: ['Call back']}},
    `${LAST} Deciding needs a connection.\nLeave: two days\nYesterday\n<img src=x onerror=said.push(1)>\n${LAST} Changing a task needs a connection.\nCall back`, {}],
  ['offline', {items: {inbox: [], tasks: ['Call back']}}, `${LAST} Changing a task needs a connection.\nCall back`, {}],
  ['too-old', {}, 'This version is too old. Update it to go on.\nUpdate now', {'Update now': 'update_now'}],
  ['too-old', {code: 'failed'}, 'This version is too old. Update it to go on.\nIt did not work. Nothing was changed.\nTry again', {'Try again': 'retry'}],
  ['not-set-up', {}, 'This program is not set up on this PC. Ask your administrator.\nClose', {Close: 'close'}],
  ['support-ask', {name: 'A. Person'}, 'A. Person wants to help you and asks to see this window. Nothing is shown unless you allow it. You can end it at any time.\nAllow\nDecline', {Allow: 'allow', Decline: 'decline'}],
  ['support-bar', {name: 'A. Person'}, 'A. Person is seeing this window.\nEnd now', {'End now': 'end_support'}],
  ['support-bar', {name: 'A. Person', code: 'covered'}, "A. Person can't see this page.\nEnd now", {'End now': 'end_support'}],
  ['strip', {}, '\u00d7', {'\u00d7': 'put_away'}],
  ['download', {code: 'failed'}, 'The file was not downloaded. Try again.\nClose', {Close: 'close'}],
  ['download', {code: 'blocked'}, 'This file was blocked. It is not from one of our sites.\nClose', {Close: 'close'}],
  ['paused', {product: 'ERP Desktop'}, 'ERP Desktop is paused for a security update. Use your phone for now.\nClose', {Close: 'close'}],
  ['unsaved', {items: ['Document', 'Sheet']}, 'You have unsaved work in Document, Sheet. If you close now, it will be lost.\nKeep working\nClose anyway', {'Keep working': 'keep_working', 'Close anyway': 'close_anyway'}],
  ['unsaved', {items: ['Mail', 'Document'], until: '14:30', product: 'ERP Desktop'}, 'ERP Desktop will pause for a security update at 14:30. Save your work in Mail, Document before then, or it will be lost.\nKeep working\nClose anyway', {'Keep working': 'keep_working', 'Close anyway': 'close_anyway'}],
];

test('every situation shows the agreed text, and each button says its own word', async () => {
  for (const [name, state, text, buttons] of table) {
    const p = await open(name, state, STRIPS.includes(name) ? {height: 44} : {});
    assert.equal(await p.texts(), text, name);
    assert.deepEqual(await p.run(`[...document.querySelectorAll('button')].filter(b=>b.offsetParent).map(b=>b.innerText)`), Object.keys(buttons), name);
    for (const [label, word] of Object.entries(buttons)) {
      if (word === 'allow') { await p.run(`tell(wcPage.state())`); await wait(WAITS); }
      await p.run(word === 'allow' ? 'said.length=0' : `said.length=0;tell(wcPage.state())`);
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

test('nothing from outside, and no error in any page', () => {
  const own = readdirSync(pages).filter((n) => /\.(html|css|js|svg)$/.test(n));
  for (const n of own.filter((n) => n.endsWith('.html'))) {
    const s = readFileSync(join(pages, n), 'utf8');
    assert.match(s, /http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'( data:)?; base-uri 'none'; form-action 'none'"/, n);
    assert.doesNotMatch(s, /https?:|<script>|<style|style="|\son\w+=/, n);
  }
  assert.deepEqual([...new Set(asked)].filter((u) => !own.includes(u.slice(1)) && u !== '/favicon.ico'), []);
  assert.deepEqual(problems.filter((p) => !/favicon|404/.test(p)), []);
  const brand = fileURLToPath(new URL('../../../../../branding/unformat/logo.svg', import.meta.url));
  assert.equal(readFileSync(join(pages, 'logo.svg'), 'utf8'), readFileSync(brand, 'utf8'));
});
