// The app's rules, without Electron, so that the unit tests run them as they are.
'use strict';
const { parse: reportOf } = require('./report.js');

// ---- addresses ------------------------------------------------------------------------------------------------------

const PAGES = 'https://wc.invalid';
const isLoopback = host => host === 'localhost' || host === '127.0.0.1';
const portOf = s => (/^[0-9]{1,5}$/.test(s) && Number(s) <= 65535 ? Number(s) : 0);
const isHostName = s => s.length <= 253 && /^[a-z0-9][a-z0-9.-]*$/.test(s);

// The parts of an address the engine has already put in its normal form. null for one with a user name or odd signs.
function parseAddress(s) {
  if (typeof s !== 'string' || s.length > 65536) return null;
  const m = /^(https?):\/\/([^/?#\\]*)([^]*)$/i.exec(s);
  if (!m || m[3].startsWith('\\')) return null;
  const scheme = m[1].toLowerCase(), colon = m[2].indexOf(':');
  const host = (colon < 0 ? m[2] : m[2].slice(0, colon)).toLowerCase();
  const port = colon < 0 ? (scheme === 'https' ? 443 : 80) : portOf(m[2].slice(colon + 1));
  if (!isHostName(host) || !port) return null;
  const usual = port === (scheme === 'https' ? 443 : 80);
  return { scheme, host, port, path: m[3].split(/[?#]/)[0] || '/', rest: m[3], origin: `${scheme}://${host}${usual ? '' : ':' + port}` };
}

// https, or http on this PC itself (test pages).
function isAppAddress(s) {
  const a = parseAddress(s);
  return !!a && (a.scheme === 'https' || isLoopback(a.host));
}

function ipv4(s) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(s);
  if (!m) return null;
  const p = m.slice(1);
  return p.every(x => String(Number(x)) === x && Number(x) <= 255) ? p.map(Number) : null;
}
// 100.64.0.0/10, the private network's own addresses.
function isPrivateNetwork(s) {
  const p = ipv4(s);
  return !!p && p[0] === 100 && p[1] >= 64 && p[1] <= 127;
}

// ---- settings -------------------------------------------------------------------------------------------------------

class Refused extends Error {}
const no = why => { throw new Refused(why); };

// {config} or {problem}; the problem never holds a value from the file.
function parseConfig(text) {
  let json;
  try { json = JSON.parse(String(text).replace(/^\uFEFF/, '')); } catch { return { problem: 'not valid JSON' }; }
  if (!json || typeof json !== 'object' || Array.isArray(json)) return { problem: 'not valid JSON' };
  try { return { config: readConfig(json) }; } catch (e) { if (e instanceof Refused) return { problem: e.message }; throw e; }
}

function readConfig(json) {
  const kind = 'a setting is not of the right kind';
  const text = name => { const v = json[name]; if (v === undefined) return ''; if (typeof v !== 'string') no(kind); return v; };
  const list = name => {
    const v = json[name];
    if (v === undefined) return [];
    if (!Array.isArray(v) || v.length > 100 || v.some(x => typeof x !== 'string' || x.length > 500)) no(kind);
    return v.filter(Boolean);
  };
  const c = { desk: text('desk'), control_url: text('control_url'), approval_url: text('approval_url'), sign_in_site: text('sign_in_site'), chat_site: text('chat_site'),
    call_server: text('call_server'), product: text('product'), name: text('name'), sites: list('sites'), hosts: list('hosts'), support_admins: list('support_admins') };
  if (!isAppAddress(c.desk)) no('desk is not an https address');
  c.deskOrigin = parseAddress(c.desk).origin;
  c.deskHost = parseAddress(c.desk).host;
  c.hasNode = !!c.control_url;
  const site = (s, why) => { const a = parseAddress(s); if (!a || !isAppAddress(s) || a.path !== '/' || /[?#]/.test(s)) no(why); return a.origin; };
  c.sites = c.sites.map(s => site(s, 'sites holds something that is not https://name'));
  if (!c.chat_site !== !c.call_server) no('chat_site and call_server: one without the other');
  if (c.chat_site) {
    c.chat_site = site(c.chat_site, 'chat_site is not https://name');
    if (!c.sites.includes(c.chat_site)) no('chat_site is not one of sites');
    // Camera and microphone are for Chat alone, and the site's name is all that tells it apart.
    if (c.chat_site === c.deskOrigin) no("chat_site is the Desk's own");
    const [address, port, more] = c.call_server.split(':');
    if (more !== undefined || !portOf(port || '') || !isPrivateNetwork(address)) no('call_server is not 100.x.y.z:port');
    if (!c.hasNode) no('call_server without control_url');
  }
  c.sites.push(c.deskOrigin);
  if (c.sign_in_site) {
    c.sign_in_site = site(c.sign_in_site, 'sign_in_site is not https://name');
    if (c.sign_in_site === c.chat_site) no('chat_site is the sign-in site');
    const a = parseAddress(c.sign_in_site);
    if (!c.hosts.some(h => h.toLowerCase().startsWith(`${a.host}:${a.port}=`))) no('hosts does not hold sign_in_site');
    c.sites.push(c.sign_in_site);
  }
  const number = (name, least, most, usual) => {
    const v = json[name] === undefined ? usual : json[name];
    if (!Number.isInteger(v) || v < least || v > most) no(`${name} is not ${least} to ${most}`);
    c[name] = v;
  };
  number('offline_hours', 0, 12, 12);
  number('support_consent_seconds', 10, 120, 30);
  number('support_session_minutes', 5, 60, 60);
  c.hostNames = [...new Set(c.hosts.map(h => h.split(':')[0].toLowerCase()))];
  if (!c.hasNode) { if (c.hosts.length) no('hosts without control_url'); return c; }
  if (!isAppAddress(c.control_url)) no('control_url is not https');
  // The node takes the Desk's place on the network from these two, and refuses to start without them.
  const approval = parseAddress(c.approval_url);
  if (!approval || !isAppAddress(c.approval_url) || approval.origin !== c.deskOrigin || approval.path === '/') no('approval_url is not an address of the Desk');
  if (!c.hosts.length) no('control_url without hosts');
  for (const h of c.hosts) {
    const m = /^([^:=]+):([0-9]+)=([^:=]+):([0-9]+)$/.exec(h);
    if (!m || !isHostName(m[1].toLowerCase()) || !portOf(m[2]) || !isPrivateNetwork(m[3]) || !portOf(m[4])) no('hosts holds an entry that is not name:port=100.x.y.z:port');
  }
  if (!c.hostNames.includes(c.deskHost)) no("hosts does not hold the Desk's name");
  return c;
}

// ---- where the window may go ----------------------------------------------------------------------------------------

const originOf = s => { const a = parseAddress(s.startsWith('blob:') ? s.slice(5) : s); return a ? a.origin : ''; };
const isOurs = (config, s) => { const o = originOf(s); return !!o && config.sites.includes(o); };

// 'load', 'block' or 'web': an address that is not ours. The Desk is told (section 16) when the person clicked it.
function decide(config, { address: s, frame = false, click = false, redirect = false }) {
  if (s === 'about:blank' || s === 'about:blank#blocked' || (frame && s === 'about:srcdoc')) return 'load';
  // The engine's own PDF reader, inside a page. No web page can load the others.
  if (frame && s.startsWith('chrome-extension://mhjfbmdgcfjbbpaeojofohoefgiehjai/')) return 'load';
  const blob = s.startsWith('blob:'), a = parseAddress(blob ? s.slice(5) : s);
  if (!a) return 'block';
  if (config.sites.includes(a.origin)) return 'load';
  return blob || !click || redirect || isLoopback(a.host) || a.host === 'wc.invalid' ? 'block' : 'web';
}

// For the log: "desk", "sign-in site", "own site 2" (its place in the setting `sites`), "own page" or "outside". Never a name
// or a path: paths carry names and tokens, and a page can write what it likes there.
function kindOf(config, s) {
  const o = originOf(s);
  if (!o) return 'outside';
  if (o === config.deskOrigin) return 'desk';
  if (o === config.sign_in_site) return 'sign-in site';
  if (o === PAGES) return 'own page';
  const at = config.sites.indexOf(o);
  return at < 0 ? 'outside' : `own site ${at + 1}`;
}

// Files only from our own sites, or made by a page of theirs. data: is in the page already; nothing is fetched.
const mayDownload = (config, s) => s.startsWith('data:') || isOurs(config, s);

const odd = s => s.length > 4000 || /[\0-\x20\\\x7F]/.test(s);
// The Desk's rule for "#open:" and "?open=": a page of the business system, without a space or a backslash.
// And the page of a file that somebody sent (P397): exactly its address.
const isReceived = p => /^\/received-file\?id=[A-Za-z0-9_-]{20,140}$/.test(p);
const isDeskPath = p => !odd(p) && (p.startsWith('/desk/') || /^\/insights(?:$|[/?])/.test(p) || isReceived(p));

// An address with the parameter "cmd" calls something on the server: never a link, however it is written. The Desk has the same rule (hasCmd in
// www/place_holder.html).
function hasCommand(s) {
  for (let n = 0, last = ''; n < 5 && s !== last; n++) {
    if (/[?&;#][\s+]*cmd[\s+]*(?:[=&;#[]|$)/i.test(s)) return true;
    last = s;
    s = s.replace(/%([0-9a-f]{2})/gi, (all, h) => String.fromCharCode(parseInt(h, 16)));
  }
  return false;
}

// A link to one of our own sites opens in the running Desk (CONTRACT.md 10). `site` is empty for the Desk's own origin; `path`
// is empty when it is the Desk's page itself. null for an address the Desk has no place for: a file, a print, the sign-in.
function linkOf(config, s) {
  const a = parseAddress(s);
  if (!a || !config.sites.includes(a.origin) || hasCommand(s)) return null;
  let rest = a.rest.startsWith('/') ? a.rest : '/' + a.rest;
  if (odd(rest)) return null;
  if (a.origin !== config.deskOrigin) return a.origin === config.sign_in_site || rest.startsWith('//') ? null : { site: a.origin, path: rest };
  if (rest.startsWith('/app/')) rest = '/desk/' + rest.slice(5);      // the business system's old addresses, which it only sends on
  if (isDeskPath(rest)) return { site: '', path: rest };
  const bare = p => p.replace(/(?!^)\/+$/, '');
  if (bare(a.path) !== bare(parseAddress(config.desk).path)) return null;
  const hash = rest.indexOf('#'), after = hash < 0 ? '' : rest.slice(hash + 1), before = hash < 0 ? rest : rest.slice(0, hash);
  if (after.startsWith('open:') && isDeskPath(after.slice(5))) return { site: '', path: after.slice(5) };
  if (before.includes('?'))
    for (const to of new URLSearchParams(before.slice(before.indexOf('?'))).getAll('open')) if (isDeskPath(to)) return { site: '', path: to };
  return { site: '', path: '' };
}

const isLogin = path => path === '/login' || path.startsWith('/login/');
// The steps of signing in and out: only these take the place of the running Desk.
function leavesDesk(config, s) {
  const a = parseAddress(s);
  if (!a) return false;
  if (a.origin !== config.deskOrigin) return a.origin === config.sign_in_site;
  return isLogin(a.path) || a.path === '/logout' || a.path.startsWith('/api/') || s.includes('cmd=web_logout');
}

// A link that a person clicks and that opens in the running Desk instead. `from`: the address of the app's frame it would lead
// away, null when it would take the Desk's own place.
function takenLink(config, s, from) {
  if (/^(?:about|blob):/.test(s) || decide(config, { address: s, frame: from !== null, click: true }) !== 'load' || leavesDesk(config, s)) return false;
  if (from === null) return true;
  const here = parseAddress(from), to = parseAddress(s);
  if (!here || !to || here.origin === to.origin || leavesDesk(config, from)) return false;
  const link = linkOf(config, s);
  return !!link && !!link.path;
}

// The page where the person signs in, by the setting: a passkey is asked for there and nowhere else.
function atSignIn(config, s) {
  const a = parseAddress(s);
  if (!a || !config.sign_in_site || a.origin !== config.sign_in_site) return false;
  return config.sign_in_site !== config.deskOrigin || isLogin(a.path);
}

// A page that came up in the Desk's place says that the sign-in failed or was cancelled.
function signInFailed(config, s, status) {
  const a = parseAddress(s), refused = status >= 400 && status < 500;
  if (!a) return false;
  if (a.origin !== config.deskOrigin) return refused && atSignIn(config, s);
  if (isLogin(a.path)) return refused;
  // Where the sign-in service sends the person back to; it says so in the address when it was refused or cancelled.
  if (!a.path.startsWith('/api/method/') || !a.path.includes('.oauth2_logins.')) return false;
  return refused || /[?&]error=/.test(s.split('#')[0]);
}

// ---- keys -----------------------------------------------------------------------------------------------------------

// A key as before-input-event tells it -> {key, code, ctrl, alt, shift}; a letter as "R" whatever the keyboard's language.
function keyOf(input) {
  const latin = /^[a-z]$/i.test(input.key) ? input.key.toUpperCase() : /^Key[A-Z]$/.test(input.code) && !/^[\x21-\x7E]$/.test(input.key) ? input.code[3] : '';
  return { key: latin || (input.code === 'Space' ? ' ' : input.key), code: input.code, ctrl: !!input.control, alt: !!input.alt, shift: !!input.shift };
}

// "app-next", "app-previous", "tab-next", "tab-previous", "commands" or "home"; empty: not one of the Desk's.
function deskWord(k) {
  if (k.ctrl === k.alt) return '';
  if (k.ctrl) return k.code === 'Backquote' ? (k.shift ? 'app-previous' : 'app-next') : k.key === 'Tab' ? (k.shift ? 'tab-previous' : 'tab-next') : '';
  return k.shift ? '' : k.key === ' ' ? 'commands' : k.key === 'Home' || k.code === 'Backquote' ? 'home' : '';
}

// 'desk': the Desk gets its word, whichever frame has the keyboard. 'nothing': nobody gets it. 'print', 'find', 'zoom-in',
// 'zoom-out', 'zoom-usual': the page first, then the app does it. 'page': the page's alone: Electron has no commands of its own.
function route(k) {
  // Nowhere: the window never closes by a key, and no page loads again.
  if ((k.key === 'F4' && k.alt) || (k.key === 'F5' && !k.alt) || k.key === 'BrowserRefresh') return 'nothing';
  if (k.ctrl && k.alt) return 'page';      // AltGr on many keyboards: it types characters
  if (deskWord(k)) return 'desk';
  if (k.ctrl) {
    if (k.key === 'R' || (k.key === 'N' && !k.shift)) return 'nothing';
    if (k.key === '+' || k.key === '=') return 'zoom-in';
    if (k.key === '-' || k.key === '_') return 'zoom-out';
    if (k.key === '0' && !k.shift) return 'zoom-usual';
    return k.shift ? 'page' : k.key === 'P' ? 'print' : k.key === 'F' ? 'find' : 'page';
  }
  return k.alt && k.key === ' ' ? 'nothing' : 'page';      // with Shift: Windows' menu of the window
}

// After Alt+Space the Desk's box opens a moment later, and so does the strip of the app switcher: the app takes these keys, so
// the page behind knows nothing and cannot hold back what is typed next. Until the Desk's own part has the keyboard, no key
// reaches a page: letters are kept for the box, in order, and everything else does nothing, an Enter above all. The Desk's side
// answers (said); after 1.5 seconds without that the keys go their ordinary way and what was kept is dropped.
class KeyHold {
  static LONGEST = 1500;      // milliseconds; the same as in the Desk's own pages
  number = 0; #last = 0; #at = 0; #asked = false; #text = ''; box = false;
  // A key of the Desk's: "commands" and the two of the switcher start it, any other ends it. The number for the Desk; 0: no hold.
  start(word, now) {
    this.#text = '';
    this.box = word === 'commands';
    this.#asked = false;
    if (!this.box && !word.startsWith('app-')) return (this.number = 0);
    this.#at = now;
    return (this.number = ++this.#last);
  }
  holds(now) { return !!this.number && now - this.#at < KeyHold.LONGEST; }
  // Ctrl, Alt, Shift and the locks: whoever waits for one of them being let go hears it.
  static passes(key) { return ['Control', 'Alt', 'Shift', 'AltGraph', 'Meta', 'CapsLock', 'NumLock', 'ScrollLock'].includes(key); }
  type(c) { if (this.box && [...c].length === 1 && !/[\0-\x1F\x7F-\x9F]/.test(c) && this.#text.length < 200) this.#text += c; }
  // state: "box" (its text field has the keyboard), "desk" (another part of the Desk has it), "page" (a frame), "free" (nothing
  // will open). deskFocused: the engine too sends the keys to the Desk's own page now. 'done', 'ask' or 'type'.
  said(number, state, deskFocused, now) {
    if (!this.holds(now) || number !== String(this.number)) return 'done';      // an answer to a key before this one, or too late
    let there = this.box ? state === 'box' && deskFocused : state === 'desk' && deskFocused;
    // The switcher was quick, or there is nothing to switch to: one more turn, so that the engine knows about the new frame.
    if (!this.box && state === 'page') { there = this.#asked; this.#asked = true; }
    if (state !== 'free' && !there) return 'ask';
    if (state !== 'free' && this.#text) return 'type';
    this.number = 0;
    this.#text = '';
    return 'done';
  }
  take() { const t = this.#text; this.#text = ''; return t; }
}

// From a key of the Desk's popups (applications, tabs) until Ctrl is let go. The arrow keys and Enter are words for the Desk in that time, and no page sees them,
// wherever the keyboard is; then the Desk hears once that Ctrl was let go. Enter is the last of them, until the next such key.
class Switching {
  static WORDS = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down', Enter: 'enter' };
  on = false; open = false;
  begins(word) { if (/^(?:app|tab)-/.test(word)) this.on = this.open = true; }
  word(key) {
    const word = this.open && Object.hasOwn(Switching.WORDS, key) ? Switching.WORDS[key] : '';
    if (word === 'enter') this.open = false;
    return word;
  }
  ends() { const was = this.on; this.on = this.open = false; return was; }      // true once for each
}

// Esc twice within two seconds puts the window away, when nothing had a use for either. Whoever could have one says so after each press: the page with the
// keyboard, and the Desk for its own boxes. While one has not said it, the press counts as used.
class EscapeTwice {
  static WITHIN = 2000;
  #first = null; #now = null; #last = -Infinity;      // the last: when the press before came, also one that did not count
  clear(now) { this.#first = this.#now = null; if (now !== undefined) this.#last = now; }
  // waits: who still has a say. true: the second one of two.
  press(now, waits) {
    if (this.#now) this.#first = null;
    this.#now = { at: now, from: this.#last < now ? (this.#last + now) / 2 : -Infinity, waits: new Set(waits) };
    this.#last = now;
    return this.#settle();
  }
  // at: the time of the page's key. An answer to the press before this one is none to this one. We hear of a key later than it was pressed when we are
  // busy, so its time only has to be nearer to this press than to the one before.
  said(who, used, at = Infinity) {
    if (used) { this.clear(); return false; }
    if (!this.#now || !this.#now.waits.has(who) || at < this.#now.from) return false;
    this.#now.waits.delete(who);
    return this.#settle();
  }
  #settle() {
    const { at, waits } = this.#now;
    if (waits.size) return false;
    const twice = this.#first !== null && at - this.#first <= EscapeTwice.WITHIN;
    this.#now = null;
    this.#first = twice ? null : at;
    return twice;
  }
}
// Our pages that stand in the Desk's place and ask nothing.
const COVERS = ['start', 'approval', 'signin-failed', 'no-bluetooth', 'offline', 'too-old', 'not-set-up', 'paused'];

// ---- whose download it is --------------------------------------------------------------------------------------------

// What a page asked for before a sign-out may be answered only after it, in the next person's time: that file does not come.
class FileRequests {
  #asked = new Set(); #before = new Set(); closed = false;
  asked(address) { if (this.closed) return false; if (!address.startsWith('data:')) this.#asked.add(address); return true; }
  came(first, last) {
    this.failed(first, last);
    const a = this.#before.delete(first), b = this.#before.delete(last);
    return !a && !b && !this.closed;
  }
  failed(first, last) { this.#asked.delete(first); this.#asked.delete(last); }
  // pageStays: the Desk said so itself, and its page is there until the next one starts.
  signedOut(pageStays) { for (const a of this.#asked) this.#before.add(a); this.#asked.clear(); this.closed = pageStays; }
  newPage() { this.closed = false; }
}

// ---- the proxy to the node -----------------------------------------------------------------------------------------

// A listed host never goes any other way: without the node it is sent to a dead port and fails.
class ProxyRule {
  static DEAD_PORT = 9;
  static USER = 'wc';
  #answers = 0; #password;
  constructor(hosts = [], port = 0, password = '') { this.hosts = hosts; this.port = port; this.#password = password; }
  get open() { return this.port > 0; }
  covers(host) { return this.hosts.includes(host.replace(/\.$/, '').toLowerCase()); }
  script() {
    return `function FindProxyForURL(url, host) { var h = ${JSON.stringify(Object.fromEntries(this.hosts.map(h => [h, 1])))}; host = host.toLowerCase().replace(/\\.$/, '');` +
      ` return h.hasOwnProperty(host) ? 'PROXY 127.0.0.1:${this.open ? this.port : ProxyRule.DEAD_PORT}' : 'DIRECT'; }`;
  }
  address() { return 'data:application/x-ns-proxy-autoconfig;base64,' + Buffer.from(this.script()).toString('base64'); }
  // The password, only for our own node's question; null for every other. It stops after 200 answers in a row that were not accepted.
  answer({ isProxy, host, port, realm, scheme }) {
    if (!this.open || !isProxy || host !== '127.0.0.1' || port !== this.port || realm !== 'wc' || String(scheme).toLowerCase() !== 'basic' || ++this.#answers > 200) return null;
    return this.#password;
  }
  accepted() { this.#answers = 0; }
}
// The engine looks names up ahead of a click ("prefetch") without asking the proxy: our private names never leave the PC that way.
const resolverRules = hosts => hosts.map(h => `MAP ${h} ~NOTFOUND`).join(' , ');

// ---- calls ----------------------------------------------------------------------------------------------------------

const isChat = (config, s) => !!config.chat_site && (parseAddress(s) || {}).origin === config.chat_site;
// asked: 'camera', 'microphone', 'screen', 'sound'. 'no', 'give' (without a question) or 'pick' (the person picks what to share).
function mayCapture(config, origin, asked) {
  if (!asked.length || !isChat(config, origin)) return 'no';
  if (asked.every(a => a === 'camera' || a === 'microphone')) return 'give';
  // The PC's sound only together with a picture that was picked; never mixed with the camera or the microphone.
  return asked.includes('screen') && asked.every(a => a === 'screen' || a === 'sound') ? 'pick' : 'no';
}

// ---- the node's lines ----------------------------------------------------------------------------------------------

function nodeHello(config, start) {
  const j = { t: 'config', v: 1, proxy_password: start.proxy_password, helper_token: start.helper_token, control_url: config.control_url, state_dir: start.state_dir, hosts: config.hosts,
    device_name: start.device_name, downloads_dir: start.downloads_dir, approval_url: config.approval_url, support_admins: config.support_admins,
    support_consent_seconds: config.support_consent_seconds, support_session_minutes: config.support_session_minutes };
  if (config.call_server) Object.assign(j, { call_server: config.call_server, call_password: start.call_password });
  return JSON.stringify(j);
}

const END_REASONS = ['cancelled', 'declined', 'no_answer', 'ended_person', 'ended_helper', 'lost', 'time_limit', 'not_allowed', 'cover_failed', 'signed_out'];
// null for an unknown or damaged line.
function parseNodeLine(line) {
  if (line.length > 64 * 1024) return null;
  let j;
  try { j = JSON.parse(line); } catch { return null; }
  if (!j || typeof j !== 'object' || Array.isArray(j)) return null;
  const text = (name, most) => (typeof j[name] === 'string' ? j[name].slice(0, most) : '');
  const port = name => (Number.isInteger(j[name]) && j[name] >= 1024 && j[name] <= 65535 ? j[name] : 0);
  switch (j.t) {
    case 'state':
      return ['starting', 'needs_approval', 'connected', 'lost', 'failed'].includes(j.state) ? { t: 'state', state: j.state, code: text('code', 80) } : null;
    case 'ports':
      return port('proxy') ? { t: 'ports', proxy: port('proxy'), helper: port('helper'), calls: port('calls') } : null;
    case 'support_ask': case 'support_started': case 'support_ended': {
      const id = text('id', 200), reason = text('reason', 40);
      return id ? { t: j.t, id, name: text('name', 200), reason: END_REASONS.includes(reason) ? reason : 'lost' } : null;
    }
    case 'fault_signed':
      return Number.isSafeInteger(j.seq) ? { t: 'fault_signed', seq: j.seq, machine_key: /^[0-9a-f]{32}$/.test(j.machine_key) ? j.machine_key : '', signature: /^[0-9a-f]{128}$/.test(j.signature) ? j.signature : '' } : null;
    case 'phone_way':
      return typeof j.on === 'boolean' && typeof j.known === 'boolean' ? { t: j.t, on: j.on, known: j.known } : null;
    case 'phone_window':
      return /^[0-9a-f]{16}$/.test(j.id) && Number.isInteger(j.seconds) && j.seconds >= 1 && j.seconds <= 60 ? { t: j.t, id: j.id, seconds: j.seconds } : null;
    case 'phone_closed': case 'phone_refused':
      return /^[0-9a-f]{16}$/.test(j.id) ? { t: j.t, id: j.id, why: text('why', 20) } : null;
    case 'phone_note':
      return /^[0-9a-f]{16}$/.test(j.id) && /^[0-9a-f]{16}$/.test(j.number) && typeof j.note === 'string' && j.note && j.note.length <= 1000 ? { t: j.t, id: j.id, note: j.note, number: j.number } : null;
    case 'phone_quiet':
      return typeof j.on === 'boolean' ? { t: j.t, on: j.on } : null;
    case 'phone_hears':
      return { t: j.t };
    case 'phone_deaf':
      return { t: j.t, why: /^[a-z_]{1,20}$/.test(j.why) ? j.why : 'other' };
    case 'support_cover_ok':
      return Number.isSafeInteger(j.seq) && j.seq >= 0 ? { t: 'support_cover_ok', seq: j.seq } : null;
  }
  return null;
}
// Seconds before the node is started again. A node that stayed connected for a minute starts it over.
const restartPause = failures => [1, 2, 5, 15, 30, 60][Math.max(0, Math.min(5, failures))];

// ---- what the Desk and our pages may say ---------------------------------------------------------------------------

const NOTICES = {
  approval: 'An approval is waiting for you.',
  mail: 'You have new mail.',
  chat: 'You have a new chat message.',
  task: 'A task is overdue.',
  file: 'Someone wants to send you a file.',
  signin: 'Sign in again to keep getting notifications.',
  help: 'Someone is seeking help.',
};
const noticeText = kind => (typeof kind === 'string' && Object.hasOwn(NOTICES, kind) ? NOTICES[kind] : null);

// A call in Chat: the name and the time until its ringing ends come from the Desk, the words are ours. The name is one line of plain text, and is never logged.
const callOf = a => {
  if (!a || typeof a !== 'object' || typeof a.name !== 'string' || a.name.length > 200 || typeof a.room !== 'boolean' || !Number.isInteger(a.left) || a.left < 1 || a.left > 600000) return null;
  const name = [...a.name.replace(/[\u0000-\u001f\u007f-\u009f\u200b\u200e\u200f\u2028-\u202e\u2060-\u206f\ufeff]+/g, ' ').replace(/\s+/g, ' ').trim()].slice(0, 80).join('');
  return name ? { name, room: a.room, left: a.left } : null;
};
const callText = call => (call.room ? 'Call started in ' + call.name + '.' : call.name + ' is calling.');

const CALL_MOST = 512 * 1024;
const isId = s => typeof s === 'string' && /^[A-Za-z0-9_-]{1,140}$/.test(s);
const sizeOf = args => { try { return JSON.stringify(args).length; } catch { return Infinity; } };
function lines(list) {
  if (!Array.isArray(list) || list.length > 50) return null;
  const out = [];
  for (const v of list) {
    if (!v || typeof v !== 'object' || typeof v.title !== 'string' || v.title.length > 200) return null;
    if (v.detail !== undefined && (typeof v.detail !== 'string' || v.detail.length > 200)) return null;
    out.push({ title: v.title, detail: v.detail || '' });
  }
  return out;
}
// At most 32 whole boxes in device pixels, or everything.
function coverOf(o) {
  if (!o || typeof o !== 'object' || !Number.isSafeInteger(o.seq) || o.seq < 0) return null;
  if (o.all === true) return { seq: o.seq, all: true, boxes: [] };
  const whole = n => Number.isInteger(n) && Math.abs(n) <= 100000;
  if (!Array.isArray(o.boxes) || o.boxes.length > 32 || !o.boxes.every(b => Array.isArray(b) && b.length === 4 && b.every(whole) && b[2] >= 0 && b[3] >= 0)) return null;
  return { seq: o.seq, all: false, boxes: o.boxes.map(b => [...b]) };
}

// What the Desk may answer to a question for a website (CONTRACT.md 16).
const ASK_STATES = ['sent', 'waiting', 'allowed', 'never', 'no_reason', 'too_many', 'not_address', 'failed'];
// The name over the outside websites: whose, how strong (1 to 3), and the server's time in seconds.
function markOf(m) {
  if (!m || typeof m !== 'object' || typeof m.name !== 'string' || !m.name.trim() || m.name.length > 200) return null;
  if (![1, 2, 3].includes(m.strength) || !Number.isFinite(m.now) || m.now <= 0 || m.now > 1e11) return null;
  return { name: m.name, strength: m.strength, now: m.now };
}
// Whether an outside website may be seen: only with the name over it, or once the Desk has said that there is none (CONTRACT.md 16). After 10 seconds
// it is shown all the same, and the log says why. While another program is in front the name's window waits, and so does this.
class NameCover {
  static MOST = 10000;
  #since = null; #over = false;
  // now: milliseconds; said: the Desk has spoken in this sign-in; wanted: there is a name; drawn: it stands there; ours: our window has the keyboard.
  // '': covered, 'open', or 'silent'/'missing' once: it is open from now on, and why.
  look(now, { said, wanted, drawn, ours }) {
    if (said && (!wanted || drawn)) { this.clear(); return 'open'; }
    if (this.#over) return 'open';
    if (said && !ours) { this.#since = null; return ''; }
    if (this.#since === null) this.#since = now;
    if (now - this.#since < NameCover.MOST) return '';
    this.#over = true;
    return said ? 'missing' : 'silent';
  }
  // Nothing is to be seen now: the time does not run.
  rest() { this.#since = null; }
  clear() { this.#since = null; this.#over = false; }
}
// The same line as the Desk's own (nameText in www/place_holder.html).
function nameText(name, ms) {
  name = name.replace(/\s*\([^()]*@[^()]*\)\s*$/, '') || name;      // without the mail address
  const d = new Date(ms), two = n => String(n).padStart(2, '0');
  return name + ' \u00b7 ' + d.getDate() + ' ' + ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getMonth()] + ' ' + d.getFullYear() + ' \u00b7 ' + two(d.getHours()) + ':' + two(d.getMinutes());
}

// Full rights in the sign-in service, in a space of our window (rights.js). First the person signs in there as themselves, then the page for full rights asks for
// the passkey once more. How long it lasts: what the ERP says, counted on our own clock, sleep included, and never longer than any window can be.
const RIGHTS_START = '/flows/-/default/authentication/?next=%2Fif%2Fflow%2Ffull-rights%2F';
class RightsTime {
  static MOST = 90 * 60000;      // milliseconds: 30 minutes to begin and 60 to work, the longest there is
  static SOON = 10000; static BEAT = 60000;      // how often the ERP is asked: until somebody has signed in there, and afterwards
  #known = false; #asked = -Infinity; #answered = false;
  constructor(now) { this.until = now + RightsTime.MOST; }
  told(left, now) { this.#answered = true; if (left !== null) { this.#known = true; this.until = Math.min(this.until, now + left * 1000); } }
  left(now) { return this.#known ? Math.max(0, Math.ceil((this.until - now) / 1000)) : null; }      // null: nobody has said it
  over(now) { return now >= this.until; }
  // Whether it is time to ask. The answer is told(); without one (the network stands still) it asks again soon.
  asks(now) { if (now - this.#asked < (this.#known && this.#answered ? RightsTime.BEAT : RightsTime.SOON)) return false; this.#asked = now; this.#answered = false; return true; }
}

// A page inside the Desk's page that did not open, or null. Not one that was stopped (-3) or that we refused ourselves (-20, -22). Never more of the address than its
// origin; `frame` is the name that the Desk gave the frame, when it has the form of one: several frames have the same origin.
function frameFailure(address, status, error, name) {
  let u; try { u = new URL(address); } catch { return null; }
  if (u.protocol !== 'https:') return null;
  const code = status >= 500 ? 'SERVER_ERROR' : error < 0 && ![-3, -20, -22].includes(error) ? 'NO_ANSWER' : '';
  return code ? { origin: u.origin, code, frame: typeof name === 'string' && /^place-holder-[\w-]{1,100}$/.test(name) ? name : '' } : null;
}

// A call of window.desktopClient -> {what, ...}, or null for anything that is not exactly one of them. A file is not in here: its
// bytes come beside the call (web.give).
const isCount = n => Number.isSafeInteger(n) && n > 0, isCase = s => typeof s === 'string' && /^[A-Za-z0-9_-]{1,140}$/.test(s);
function parseDeskCall(name, args) {
  if (!Array.isArray(args) || sizeOf(args) > CALL_MOST) return null;
  const [a, b] = args, n = args.length;
  if (name === 'keyTaken' && n === 1 && typeof a === 'string' && /^[A-Za-z0-9-]{1,64}$/.test(a)) return { what: name, id: a };
  if (n === 0 && ['hello', 'takesKeys', 'signedOut', 'lock', 'restartForUpdate', 'putAway', 'web.show', 'web.hide', 'support.close', 'rights.show', 'rights.hide'].includes(name)) return { what: name };
  if (name === 'held' && n === 2 && typeof a === 'string' && /^[0-9]{1,10}$/.test(a) && ['box', 'desk', 'page', 'free'].includes(b)) return { what: name, id: a, state: b };
  if (name === 'notify' && n === 2 && noticeText(a) && Number.isInteger(b) && b >= 0 && b <= 1000000) return { what: name, kind: a, count: b };
  if (name === 'call' && n === 1) { const call = a === null ? null : callOf(a); return a === null || call ? { what: name, call } : null; }
  if (name === 'unsaved' && n === 1 && Array.isArray(a) && a.length <= 50 && a.every(x => typeof x === 'string' && x.length <= 320)) return { what: name, names: a.filter(Boolean).map(x => x.slice(0, 80)) };
  if (name === 'keepOffline' && n === 2) { const inbox = lines(a), tasks = lines(b); return inbox && tasks ? { what: name, inbox, tasks } : null; }
  if (name === 'web.sites' && n === 1 && Array.isArray(a)) return { what: name, sites: a };
  if (name === 'web.open' && n === 2 && isCount(a) && typeof b === 'string') return { what: name, n: a, id: isId(b) ? b : '' };      // it always gets an answer
  if (name === 'web.over' && n === 2 && isCount(a) && typeof b === 'boolean') return { what: name, n: a, on: b };
  if (name === 'web.tab' && n === 1 && typeof a === 'string' && /^[A-Za-z0-9_.-]{1,150}$/.test(a)) return { what: name, id: a };
  if (name === 'escaped' && n === 1 && typeof a === 'boolean') return { what: name, used: a };
  if (name === 'look' && n === 2 && typeof a === 'string' && a.length <= 20 && typeof b === 'boolean') return { what: name, colour: a, dark: b };
  if (name === 'web.answered' && n === 2 && isId(a) && ASK_STATES.includes(b)) return { what: name, id: a, state: b };
  if (name === 'web.mark' && n === 1) { const mark = a === null ? null : markOf(a); return a === null || mark ? { what: name, mark } : null; }
  if (name === 'report' && n === 2 && isCount(a)) return { what: name, n: a, report: reportOf(b) };      // it always gets an answer
  if (name === 'rights.open' && n === 2 && isCount(a) && isCase(b)) return { what: name, n: a, id: b };
  if (name === 'rights.close' && n === 1 && isCase(a)) return { what: name, id: a };
  if (name === 'rights.time' && n === 2 && isCase(a) && (b === null || (Number.isInteger(b) && b >= 0 && b <= 3600))) return { what: name, id: a, left: b };
  if (name === 'support.open' && n === 1 && isId(a)) return { what: name, id: a };
  if (name === 'support.cover' && n === 1) { const cover = coverOf(a); return cover ? { what: name, cover } : null; }
  return null;
}

const PAGE_ACTS = { start: [], approval: [], 'signin-failed': ['sign_in'], 'no-bluetooth': ['bluetooth_settings'], offline: [], 'too-old': ['update_now', 'retry'], 'not-set-up': ['close'], paused: ['close'],
  'support-ask': [], 'support-bar': ['end_support'], unsaved: ['keep_working', 'close_anyway'], silent: ['wait', 'load_again'], download: ['close'],
  web: ['new_tab', 'ask_cancel'], rights: ['end_rights'], mark: ['drawn'], find: ['close'], pick: ['close'], phone: ['press', 'qr'] };
// These name something beside the word: which question, which site, which text, which screen.
const PAGE_ACTS_OF = { 'support-ask': ['allow', 'decline'], web: ['open_site', 'show_site', 'close_site', 'back', 'forward', 'reload', 'go', 'ask'], find: ['find', 'find_next', 'find_before'], pick: ['pick'], phone: ['typed'] };
const isPage = name => Object.hasOwn(PAGE_ACTS, name);
// Only what the page in front can say.
function parsePageCall(page, name, args) {
  if (!isPage(page) || !Array.isArray(args) || sizeOf(args) > (page === 'web' ? 32000 : 2000)) return null;      // a pasted address may be long, and is refused with a word
  if (name === 'hello' && !args.length) return { what: 'hello' };
  if (name !== 'act') return null;
  if (args.length === 1) return PAGE_ACTS[page].includes(args[0]) ? { what: 'act', act: args[0] } : null;
  if (args.length !== 2 || !(PAGE_ACTS_OF[page] || []).includes(args[0]) || typeof args[1] !== 'string' || (!args[1] && page !== 'find')) return null;
  return { what: 'act', act: args[0], id: args[1] };
}

const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.svg': 'image/svg+xml' };
// The content type of a file our pages may load; empty: there is no such file.
function pageFileType(file) {
  const m = /^[a-z0-9-]{1,50}(\.[a-z]+)$/.exec(file);
  return (m && Object.hasOwn(TYPES, m[1]) && TYPES[m[1]]) || '';
}

// Support's question. It can come up under a mouse that is already clicking, so Allow counts only once the question has been in
// front for a second, and an answer only for the question that was shown.
class SupportQuestion {
  static WAIT = 1000;
  id = ''; name = ''; #shown = null;
  ask(id, name) { this.id = id; this.name = name; this.#shown = null; }
  shown(now) { this.#shown = now; }      // it came up, changed, or came out from behind something
  hidden() { this.#shown = null; }
  clear() { this.id = ''; this.name = ''; this.#shown = null; }
  get open() { return !!this.id; }
  counts(allow, id, now) { return this.open && id === this.id && (!allow || (this.#shown !== null && now - this.#shown >= SupportQuestion.WAIT)); }
}

class Notices {
  #seen = new Map();
  // True when the count grew and the window is put away.
  tell(kind, count, away) { const before = this.#seen.get(kind) || 0; this.#seen.set(kind, count); return count > before && away; }
  clear() { this.#seen.clear(); }
}

// The notice of a call: only while the window is put away and the PC is not locked, for Windows may show a notice, and with it the name, on its lock screen.
// A call that still rings when the PC is unlocked gets its notice then.
class CallNotice {
  #call = null; #shown = false;
  set(call, now) { if (call) this.#shown = false; this.#call = call && { ...call, ends: now + call.left }; }
  // 'show' or 'take' when something has to be done, else ''
  look(now, away, locked) {
    if (this.#call && now >= this.#call.ends) this.#call = null;
    const wanted = !!this.#call && away && !locked;
    if (wanted === this.#shown) return '';
    this.#shown = wanted;
    return wanted ? 'show' : 'take';
  }
  get text() { return this.#call ? callText(this.#call) : ''; }
}

// The last copy, in memory only. The clock counts milliseconds since Windows started, sleep included.
class OfflineCopy {
  #inbox = []; #tasks = []; #at = 0;
  keep(inbox, tasks, now) { this.#inbox = inbox; this.#tasks = tasks; this.#at = now; }
  clear() { this.#inbox = []; this.#tasks = []; }
  check(now, hours) { if (now < this.#at || now - this.#at >= hours * 3600000) this.clear(); }
  get empty() { return !this.#inbox.length && !this.#tasks.length; }
  items() { return { inbox: this.#inbox, tasks: this.#tasks }; }
}

// ---- copies of the screen ----------------------------------------------------------------------------------------------

// Whether Windows keeps our window out of every copy of the screen. Yes, until the ERP says that copies are allowed, and but for the time a person
// shares a whole screen that our window is on, or a helper looks: Windows gives the node (PrintWindow) a black picture otherwise. The page's own part (preload-desk.js) says each second that such a share runs; it counts only after
// a pick by the person, and when it stops, for whatever reason, the block is back.
class CopyBlock {
  static BEGINS = 10000; static BEAT = 3500;
  #off = false; #missed = 0; #shares = new Map();
  setting(blocked) { this.#off = blocked === false; this.#missed = 0; }
  // What the ERP said. One missed answer (none at all, a refusal, nonsense) changes nothing; after two in a row it is blocked again. Gives whether it was an answer.
  said(answer) { const yes = typeof answer === 'boolean'; if (yes) this.setting(answer); else if (++this.#missed >= 2) this.#off = false; return yes; }
  // display: of the picked screen, '' when it is not known. Anything but a screen needs no pause: our own window is never offered.
  picked(frame, source, now) { if (String(source.id).startsWith('screen:')) this.#shares.set(frame, { display: String(source.display_id || ''), begins: now + CopyBlock.BEGINS, until: null }); }
  runs(frame, yes, now) {
    const s = this.#shares.get(frame);
    if (!s || (s.until === null && now > s.begins)) return false;
    if (yes) s.until = now + CopyBlock.BEAT; else if (s.until !== null) this.#shares.delete(frame);
    return true;
  }
  clear() { this.#shares.clear(); }      // the page went, or the person
  // '' (blocked), 'setting', 'help' or 'share'
  open(display, now, helped = false) {
    if (this.#off) return 'setting';
    if (helped) return 'help';
    for (const s of this.#shares.values()) if (s.until !== null && now < s.until && (!s.display || !display || s.display === String(display))) return 'share';
    return '';
  }
}

// ---- files and versions ----------------------------------------------------------------------------------------------

// The name of a file that goes into the person's Drive. It comes from a server, so it is not trusted.
function fileName(given) {
  let name = String(given).split(/[/\\]/).pop().replace(/[\0-\x1F<>:"|?*\u202A-\u202E\u2066-\u2069\u200E\u200F]/g, '_').replace(/[. ]+$/, '').replace(/^ +/, '');
  if (!/[^_.]/.test(name)) name = 'download';
  if (/^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9\u00B9\u00B2\u00B3]) *(?:\.|$)/i.test(name)) name = '_' + name;
  const dot = name.lastIndexOf('.'), has = dot > 0 && name.length - dot <= 20;
  let stem = [...(has ? name.slice(0, dot) : name)].slice(0, 120).join('');
  if (!has) stem = stem.replace(/[. ]+$/, '');
  return stem + (has ? name.slice(dot) : '');
}
const windowsName = path => path.split(/[/\\]/).pop().split(':')[0].replace(/[. ]+$/, '').toLowerCase();
// What Windows takes for the type of a file.
function fileType(path) { const name = windowsName(path), dot = name.lastIndexOf('.'); return dot < 0 ? '' : name.slice(dot + 1); }
// Whether Explorer may contact a server only because this file is in a folder on the screen, which gives that server the person's
// Windows sign-in as a hash. Each names an icon, a picture or a place, and that may be on somebody's server. Such a file is never
// taken, into Drive neither: Drive's folders come to other PCs.
const REACHING = new Set(['lnk', 'url', 'scf', 'pif', 'website', 'library-ms', 'search-ms', 'searchconnector-ms', 'theme', 'themepack', 'deskthemepack']);
function reachesOut(path) { const type = fileType(path); return REACHING.has(type) || type.startsWith('{') || windowsName(path) === 'desktop.ini'; }

// The name a server gives a file, by its header and its address.
function nameFrom(disposition, address) {
  const star = /filename\*\s*=\s*(?:UTF-8|utf-8)''([^;\s]+)/.exec(disposition || '');
  if (star) { try { return fileName(decodeURIComponent(star[1])); } catch { /* the plain one */ } }
  const quoted = /filename\s*=\s*"((?:[^"\\]|\\.)*)"/i.exec(disposition || ''), bare = /filename\s*=\s*([^;"\s][^;]*)/i.exec(disposition || '');
  if (quoted) return fileName(Buffer.from(quoted[1].replace(/\\(.)/g, '$1'), 'latin1').toString('utf8').replace(/\uFFFD/g, '_'));
  if (bare) return fileName(bare[1].trim());
  const a = parseAddress(address);
  let last = a ? a.path.split('/').pop() : '';
  try { last = decodeURIComponent(last); } catch { /* as it is */ }
  return fileName(last);
}

// Whether a variable of this name, left in the person's environment, would weaken the engine or the node.
const WEAK = new Set(['sslkeylogfile', 'chrome_log_file', 'chrome_headless', 'google_api_key', 'google_default_client_id', 'google_default_client_secret', 'breakpad_dump_location', 'icu_data', 'godebug',
  'chrome_devel_sandbox']);
const weakensUs = variable => { const n = variable.toLowerCase(); return WEAK.has(n) || /^(?:cef_crash_reporter_|vk_|angle_|dawn_|electron_|node_)/.test(n); };

// Whether a start argument lets another program into the engine. The only argument of ours is --autostart; Windows itself adds
// nothing. Everything else ends the program, so a list of dangerous names cannot be too short.
const badArguments = args => args.filter(a => a !== '--autostart');

// How update.exe ended, as the word of the page "too-old": only a cause that it knows (update/internal/wcu/texts.go has the same numbers).
const CAUSES = { 10: 'disk', 11: 'network', 12: 'damaged', 13: 'open', 14: 'busy' };
const updateWord = code => CAUSES[code] || 'failed';
// The same sentences as on that page, for the box in front of the Desk.
const UPDATE_TEXTS = {
  failed: 'It did not work. Nothing was changed.',
  disk: 'The disk is full. Nothing was changed.',
  network: 'No connection. Nothing was changed.',
  damaged: 'The file is damaged. Nothing was changed.',
  open: 'The program is still open. Restart the PC.',
  busy: 'An update is running. Try again in a minute.',
};

// -1, 0 or 1; "v" in front does not count.
function compareVersions(a, b) {
  const parts = s => s.replace(/^v/, '').split('.').map(x => parseInt(x, 10) || 0), x = parts(a), y = parts(b);
  for (let i = 0; i < Math.max(x.length, y.length); i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0) ? -1 : 1;
  return 0;
}
const object = text => { try { const j = JSON.parse(String(text).replace(/^\uFEFF/, '')); return j && typeof j === 'object' && !Array.isArray(j) ? j : {}; } catch { return {}; } };
// too-old.json: {"version", "after"}. True when this version is older and that day is over.
function isTooOld(text, version, today) {
  const j = object(text);
  return typeof j.version === 'string' && !!j.version && typeof j.after === 'string' && /^....-..-..$/.test(j.after) && compareVersions(version, j.version) < 0 && today > j.after;
}
// update-ready.json: the version when it is newer than this one, else ''.
function readyVersion(text, version) {
  const v = object(text).version;
  return typeof v === 'string' && /^[0-9.]{1,24}$/.test(v) && compareVersions(v, version) > 0 ? v : '';
}
// update-status.json: when the updater last looked with success, "" when it never did.
const lastGood = text => { const g = object(text).last_good; return typeof g === 'string' && g.length <= 40 ? g : ''; };

// How long a security pause waits for unsaved work: 30 minutes from the first look that asked for it while work was open. After
// that it comes anyway. Nothing starts the time anew but a pause that was lifted and set again. `now` counts sleep and does not
// follow the PC's clock. After a restart nothing is open, so the pause comes at once.
class PauseWait {
  static SECONDS = 30 * 60;
  #since = null;
  constructor(seconds = PauseWait.SECONDS) { this.seconds = seconds; }
  waits(pause, open, now) {
    if (!pause) { this.#since = null; return false; }
    if (!open) return false;
    if (this.#since === null) this.#since = now;
    return !this.over(now);
  }
  over(now) { return this.#since !== null && now - this.#since >= this.seconds * 1000; }
  left(now) { return this.#since === null ? this.seconds : this.over(now) ? 0 : this.seconds - Math.floor((now - this.#since) / 1000); }
}

// While paused the app installs a waiting update by itself: once for each good look of the updater, so an update that does not
// take, or a previous version that comes back, never makes it start again and again. data\pause.json keeps this over the restart:
// the last good look at that time and until when (seconds since 1970) the window starts put away, "" for in front.
const STARTS_AWAY_SECONDS = 5 * 60;
const pauseTry = {
  read(text) { const j = object(text); return typeof j.good === 'string' && typeof j.until === 'string' ? { good: j.good, until: j.until } : null; },
  write: t => JSON.stringify({ good: t.good, until: t.until }),
  // Not further ahead than we ever write it: the PC's clock may have been set back.
  startsAway: (t, now) => /^[0-9]{1,15}$/.test(t.until) && now < Number(t.until) && Number(t.until) - now <= STARTS_AWAY_SECONDS,
};

// Where a file came from, for the Desk: site and path, by which it knows a file that is in Drive already. Without what follows the
// "?", which can hold a key of that address.
function fromOf(address) { try { const u = new URL(address); return /^https?:$/.test(u.protocol) ? u.origin + u.pathname : originOf(address); } catch { return ''; } }

// Which program asks, for the sign-in service: it chooses the text of a refusal by it and nothing else. Only for its host, and never
// in the outside websites' session.
const CLIENT_COOKIE = 'unformat_client';
const clientCookie = config => (config.sign_in_site ? { url: config.sign_in_site + '/', name: CLIENT_COOKIE, value: 'desktop', secure: true, httpOnly: true, sameSite: 'lax' } : null);

// What stays on the PC when a person has signed out: the name of this program (above), and two of the ERP's that hold nobody's data: a random number
// by which open pages see that a sign-out happened, and the mark for "signed out by a sign-in on another computer", which the sign-in page shows.
const KEPT_COOKIES = [CLIENT_COOKIE, 'cloud_logout_epoch', 'cloud_signed_out_elsewhere'];
// cookies: [{name, domain, path, at (when it was set last, 0: before this start)}]; since: when the person's page was left. What was set after
// that belongs to the sign-in that comes next. Not the ERP's sign-in of somebody who has left (past: its values): the ERP sets it again with every
// answer, a late one too. It never gives the same value to a new sign-in.
const cookiesToGo = (cookies, since, past = new Set()) => cookies.filter(c => !KEPT_COOKIES.includes(c.name) && (!(c.at >= since) || (c.name === 'sid' && past.has(c.value))));
const cookieKey = c => `${c.name}\n${c.domain}\n${c.path}`;
const reaches = (cookie, address) => { const a = parseAddress(address), d = String(cookie.domain).replace(/^\./, ''); return !!a && (a.host === d || a.host.endsWith('.' + d)); };
// Whether the one who is in the Desk now is the one of before: only when the ERP's sign-in is the same one (sid), or names the same user both times
// (user; that cookie is gone after a restart). Not known counts as another person.
const samePerson = (before, now) => ['sid', 'user'].some(k => !!before[k] && before[k] !== 'Guest' && before[k] === now[k]);
const NOBODYS = /^\/(?:api|logout|signed-out|outpost\.goauthentik\.io)(?:\/|$)/;
// Whether a page is the Desk with a person in it, and not a step of a sign-in or a sign-out.
function isDeskPage(config, address) {
  const a = parseAddress(address);
  return !!a && a.origin === config.deskOrigin && !isLogin(a.path) && !address.includes('cmd=web_logout') && !NOBODYS.test(a.path);
}

// The address of the Desk's sign-out: the server ends the sign-in there, and at the sign-in service after it. Asked for twice it does the same again.
function isSignOut(config, address) { const a = parseAddress(address); return !!a && a.origin === config.deskOrigin && a.path === '/api/method/erpnext_drive_integrations.portal.sso.finish_logout'; }

// Where that address leads next: the sign-in service's own sign-out, behind the Desk's address or on its own site (portal/sso.py, finish_logout).
function isServiceSignOut(config, address) {
  const a = parseAddress(address);
  return !!a && ((a.origin === config.deskOrigin && a.path === '/outpost.goauthentik.io/sign_out') || (!!config.sign_in_site && a.origin === config.sign_in_site && a.path.endsWith('/end-session/')));
}

// Whether a page of ours is one that a person works in: the Desk, or an app's own page in its place.
function keepsThings(config, address) {
  const a = parseAddress(address);
  return isDeskPage(config, address) || (!!a && a.origin !== config.deskOrigin && isOurs(config, address) && !atSignIn(config, address) && !address.includes('cmd=web_logout') && !NOBODYS.test(a.path));
}

// Whether the Desk's page is still the one that says what a helper may not see. While it may be leaving, or has not answered for 2 seconds, everything is
// covered; once it is gone the view is closed. A page that a dialog of its own stops does not answer either: hence 30 seconds until that counts as gone.
class DeskWatch {
  static SLOW = 2000; static GONE = 30000;
  covered = false; gone = false; #going = false; #asked = null;
  begins() { Object.assign(this, { covered: this.#going, gone: false }); this.#asked = null; }      // a new view
  goes() { this.#going = this.covered = true; }                      // a new document was asked for
  stays() { this.#going = false; this.#asked = null; if (!this.gone) this.covered = false; }      // it did not come: a download, or a no
  left() { const first = !this.gone; this.#going = false; this.covered = this.gone = true; return first; }      // true once in each view
  // Every second of a view: 'ask' the page something, 'gone', or ''.
  tick(now) {
    if (this.gone) return '';
    if (this.#asked === null) { this.#asked = now; return 'ask'; }
    if (now - this.#asked >= DeskWatch.SLOW) this.covered = true;
    return now - this.#asked >= DeskWatch.GONE ? 'gone' : '';
  }
  slow() { this.covered = true; }      // the engine says so; the end is decided by tick
  answered() { this.#asked = null; if (!this.gone && !this.#going) this.covered = false; }
}

// The Desk's boxes, moved down to where its page stands. `down` need not be whole (125 and 150 %): up and down to whole pixels, never smaller.
const moveBoxes = (boxes, down) => boxes.map(([x, y, w, h]) => { const top = Math.floor(y + down); return [x, top, w, Math.ceil(y + down + h) - top]; });

module.exports = { hasCommand, isReceived, samePerson, keepsThings, fromOf, KEPT_COOKIES, cookiesToGo, cookieKey, reaches, isDeskPage, isSignOut, isServiceSignOut, moveBoxes, DeskWatch, CLIENT_COOKIE, clientCookie, PAGES, parseAddress, isAppAddress, ipv4, isPrivateNetwork, isHostName, isLoopback, parseConfig, decide, isOurs, originOf, kindOf, mayDownload, linkOf, leavesDesk, takenLink, atSignIn, signInFailed,
  keyOf, deskWord, route, KeyHold, Switching, EscapeTwice, COVERS, FileRequests, ProxyRule, resolverRules, isChat, mayCapture, nodeHello, parseNodeLine, restartPause, noticeText, RIGHTS_START, RightsTime, parseDeskCall, frameFailure, nameText, NameCover, isCount, CALL_MOST, coverOf, isPage, parsePageCall,
  pageFileType, SupportQuestion, Notices, CallNotice, OfflineCopy, CopyBlock, fileName, fileType, reachesOut, nameFrom, weakensUs, badArguments, updateWord, UPDATE_TEXTS, compareVersions, isTooOld, readyVersion, lastGood, PauseWait, pauseTry, STARTS_AWAY_SECONDS };
