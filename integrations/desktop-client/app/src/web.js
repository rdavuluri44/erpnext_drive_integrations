// Outside websites (CONTRACT.md 16): which host may be reached, and the filter that is the outside session's only way out.
'use strict';
const http = require('node:http');
const net = require('node:net');
const dns = require('node:dns');
const crypto = require('node:crypto');
const { parseAddress, ipv4, isHostName } = require('./core.js');

const LIMITS = { sites: 100, hosts: 400, siteHosts: 20 };
const GROUPS = ['mail', 'transfer', 'storage', 'social'];
const isHost = h => typeof h === 'string' && isHostName(h) && h.includes('.') && !h.endsWith('.') && !ipv4(h);
const under = (host, entry) => host === entry || host.endsWith('.' + entry);

// web_never.json -> every host in it; null when it is not exactly in its form. Then nothing opens at all.
function readNever(text) {
  let j;
  try { j = JSON.parse(text); } catch { return null; }
  if (!j || j.version !== 1 || !j.hosts || typeof j.hosts !== 'object' || Object.keys(j.hosts).sort().join() !== [...GROUPS].sort().join()) return null;
  const all = GROUPS.flatMap(g => (Array.isArray(j.hosts[g]) ? j.hosts[g] : [null]));
  return all.every(isHost) ? all : null;
}

// The Desk's list -> clean sites, or null when anything in it is wrong: a list is taken whole or not at all.
function readSites(list) {
  if (!Array.isArray(list) || list.length > LIMITS.sites) return null;
  const out = [], ids = new Set();
  let hosts = 0;
  for (const s of list) {
    if (!s || typeof s !== 'object' || typeof s.id !== 'string' || !/^[A-Za-z0-9_-]{1,140}$/.test(s.id) || ids.has(s.id) || typeof s.name !== 'string' || !s.name || s.name.length > 200) return null;
    if (!Array.isArray(s.hosts) || !s.hosts.length || s.hosts.length > LIMITS.siteHosts || !s.hosts.every(isHost)) return null;
    const a = parseAddress(s.url);
    if (!a || a.scheme !== 'https' || a.port !== 443 || !s.hosts.some(h => under(a.host, h))) return null;
    hosts += s.hosts.length;
    ids.add(s.id);
    out.push({ id: s.id, name: s.name, url: s.url, hosts: [...s.hosts], media: s.media === true, upload: s.upload === true, download: s.download === true });
  }
  return hosts > LIMITS.hosts ? null : out;
}

class Sites {
  #ours;
  // ours: host names of our own sites; they never open here, whatever the list says.
  constructor(never, ours = []) { this.never = never; this.#ours = ours; this.list = []; }
  set(list) { const sites = readSites(list); if (!sites) return false; this.list = sites; return true; }
  clear() { this.list = []; }
  get(id) { return this.list.find(s => s.id === id) || null; }
  // The site a host belongs to, or null: refused. The list of what is never allowed wins.
  ofHost(host) {
    const h = String(host).toLowerCase().replace(/\.$/, '');
    if (!this.never || this.never.some(n => under(h, n)) || this.#ours.some(o => under(h, o))) return null;
    return this.list.find(s => s.hosts.some(x => under(h, x))) || null;
  }
  of(address) { const a = parseAddress(address); return a && a.scheme === 'https' && a.port === 443 ? this.ofHost(a.host) : null; }
}

// The PC itself, its home or office network, the private network, and everything that is no ordinary internet address.
function isInside(address) {
  const p = ipv4(address);
  if (p) {
    const [a, b, c] = p;
    return a === 0 || a === 10 || a === 127 || a >= 224 || (a === 100 && b >= 64 && b <= 127) || (a === 169 && b === 254) || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) ||
      (a === 192 && b === 0 && (c === 0 || c === 2)) || (a === 198 && (b === 18 || b === 19)) || (a === 198 && b === 51 && c === 100) || (a === 203 && b === 0 && c === 113) || (a === 192 && b === 88 && c === 99);
  }
  if (!net.isIPv6(address)) return true;
  // Only 2000::/3 is the internet; out of it, the ways that carry an IPv4 address inside (6to4, Teredo) and the examples' range.
  const [first, second] = new URL(`http://[${address.split('%')[0]}]/`).hostname.slice(1).split(':').map(x => parseInt(x || '0', 16));
  return !(first >= 0x2000 && first <= 0x3fff) || first === 0x2002 || (first === 0x2001 && (second === 0 || second === 0xdb8));
}

// A proxy on 127.0.0.1 with a password of this start. https only, port 443, listed hosts only. It looks the name up itself, connects
// to that same address, and never to one inside: a listed name that leads into the private network goes nowhere.
class Filter {
  #server; #sockets = new Set(); #password = crypto.randomBytes(32).toString('hex');
  static USER = 'wc-web';
  static MOST = 500;
  port = 0;
  constructor(sites, { lookup = dns.promises.lookup, inside = isInside, to = 443, blocked = () => {} } = {}) {
    const refuse = (s, code, more = '') => { s.end(`HTTP/1.1 ${code}\r\n${more}Content-Length: 0\r\nConnection: close\r\n\r\n`); };
    const wanted = Buffer.from('Basic ' + Buffer.from(`${Filter.USER}:${this.#password}`).toString('base64'));
    const known = given => { const g = Buffer.from(String(given || '')); return g.length === wanted.length && crypto.timingSafeEqual(g, wanted); };
    const ASK = 'Proxy-Authenticate: Basic realm="wc-web"\r\n';
    // Never plain http: what comes that way can be changed on the way, and nothing listed needs it.
    this.#server = http.createServer((q, a) => { if (known(q.headers['proxy-authorization'])) a.writeHead(403); else a.writeHead(407, { 'Proxy-Authenticate': 'Basic realm="wc-web"' }); a.end(); });
    this.#server.on('connection', s => { if (this.#sockets.size >= Filter.MOST) { s.destroy(); return; } this.#sockets.add(s); s.on('close', () => this.#sockets.delete(s)); s.on('error', () => {}); });
    this.#server.on('connect', async (q, s, head) => {
      s.on('error', () => s.destroy());
      if (!known(q.headers['proxy-authorization'])) return refuse(s, '407 Proxy Authentication Required', ASK);
      const m = /^([^:[\]]+):([0-9]+)$/.exec(q.url), host = m ? m[1].toLowerCase() : '';
      if (!m || m[2] !== '443' || !sites.ofHost(host)) { blocked(host); return refuse(s, '403 Forbidden'); }
      let found;
      try { found = await lookup(host, { all: true, verbatim: true }); } catch { return refuse(s, '502 Bad Gateway'); }
      const good = found.filter(f => !inside(f.address));
      if (!good.length || good.length !== found.length) { blocked(host); return refuse(s, '403 Forbidden'); }
      let up = null;
      for (const f of good.slice(0, 4)) { up = await reach(f.address, to); if (up || s.destroyed) break; }
      if (!up) return refuse(s, '502 Bad Gateway');
      if (s.destroyed || !sites.ofHost(host)) { up.destroy(); s.destroy(); return; }
      this.#sockets.add(up);
      up.host = s.host = host;
      const end = () => { up.destroy(); s.destroy(); };
      up.on('error', end).on('close', () => { this.#sockets.delete(up); s.destroy(); });
      s.on('close', end);
      s.write('HTTP/1.1 200 Connection Established\r\n\r\n');
      if (head.length) up.write(head);
      up.pipe(s).pipe(up);
    });
    this.#server.on('clientError', (e, s) => s.destroy());
    this.sites = sites;
  }
  start() { return new Promise((yes, no) => { this.#server.once('error', no); this.#server.listen(0, '127.0.0.1', () => { this.port = this.#server.address().port; yes(this.port); }); }); }
  get rules() { return { mode: 'fixed_servers', proxyRules: `http://127.0.0.1:${this.port}`, proxyBypassRules: '<-loopback>' }; }
  answer({ isProxy, host, port, realm, scheme }) {
    return this.port && isProxy && host === '127.0.0.1' && port === this.port && realm === 'wc-web' && String(scheme).toLowerCase() === 'basic' ? { user: Filter.USER, password: this.#password } : null;
  }
  // The list changed: what is open to a host that is no longer on it ends now.
  recheck() { for (const s of this.#sockets) if (s.host && !this.sites.ofHost(s.host)) s.destroy(); }
  closeAll() { for (const s of this.#sockets) s.destroy(); }
  stop() { this.port = 0; this.closeAll(); this.#server.close(); }
}

const reach = (address, port) => new Promise(done => {
  const s = net.connect({ host: address, port, timeout: 15000 });
  s.once('connect', () => { s.setTimeout(0); s.removeAllListeners(); done(s); });
  for (const bad of ['error', 'timeout']) s.once(bad, () => { s.destroy(); done(null); });
});

// What the engine must be told about a page of an outside site: everything a page may do, except downloads (without their tick) and
// "allow-modals". Without that word the engine itself prints nothing, by whatever way a page asks: Windows' print dialog could make a file. Its own
// alert and confirm go with it; src/preload-web.js puts ours in their place. The word "allow-popups-to-escape-sandbox" is missing on purpose: a new
// window has the same limits from its first moment, before any page of its own.
const SANDBOX = 'sandbox allow-scripts allow-same-origin allow-forms allow-popups allow-pointer-lock allow-orientation-lock allow-presentation ' +
  'allow-top-navigation-by-user-activation allow-storage-access-by-user-activation';
const headerOf = (headers, name) => { const k = Object.keys(headers || {}).find(x => x.toLowerCase() === name); return k ? String([].concat(headers[k])[0] || '') : ''; };
const SHOWN = /^(?:text\/(?:html|plain|css|javascript|xml)|application\/(?:xhtml\+xml|xml|json|javascript|pdf)|image\/|audio\/|video\/)/i;
// Whether the answer to a page load is a file: it says so, or the engine could not show it. pdf: an outside website's PDF is one too, because the
// engine's reader has buttons to save and to print.
function isFileAnswer(headers, pdf) {
  if (/^\s*attachment/i.test(headerOf(headers, 'content-disposition'))) return true;
  const type = headerOf(headers, 'content-type').trim();
  return !!type && (!SHOWN.test(type) || (!!pdf && /^application\/(?:x-)?pdf/i.test(type)));
}
// What a request body carries: 'file' (a form's field with a named file), 'blob' (bytes a page made, as page statistics do), or ''. The page itself made
// it; a file of the PC never reaches a page. A file field that was left empty has an empty name, and is nothing.
const PART = /content-disposition:\s*form-data;[^\r\n]*\bfilename\*?=(?:"([^"\r\n]*)"|([^;\r\n]*))[^\r\n]*/ig;
function carried(uploadData) {
  let text = '', blob = false;
  for (const p of uploadData || []) {
    if (p.file) return 'file';
    if (p.bytes) text = (text + Buffer.from(p.bytes).subarray(0, 65536).toString('latin1')).slice(-262144);
    for (const m of text.matchAll(PART)) if (m[1] || m[2]) return 'file';
    if (p.blobUUID) { if (!/filename=""[^\r\n]*\r\n(?:[^\r\n]+\r\n)*\r\n$/i.test(text)) blob = true; text = ''; }
  }
  return blob ? 'blob' : '';
}

// In every frame of an outside website, before anything can use it: no picture leaves the window.
const LOCKS = `(() => {
  delete HTMLVideoElement.prototype.requestPictureInPicture;
  Object.defineProperty(Document.prototype, 'pictureInPictureEnabled', { value: false, enumerable: true });
})()`;

// How often in a row a site may stop the window with a question of its own: three, then none for 10 seconds.
class Questions {
  static MOST = 3; static CALM = 10000;
  #number = 0; #last = -Infinity;
  may(now) { if (now - this.#last > Questions.CALM) this.#number = 0; return this.#number < Questions.MOST; }
  over(now) { this.#number++; this.#last = now; }
}

module.exports = { Questions, LOCKS, LIMITS, readNever, readSites, Sites, isInside, Filter, SANDBOX, headerOf, isFileAnswer, carried, under };
