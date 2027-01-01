// In every frame of the Desk's view, before any script of the page. Runs in the engine's sandbox and in a world of its own; the
// functions below go into the page's world with executeInMainWorld and reach nothing but what they are given. Nothing here is
// trusted: src/main.js checks again who speaks and what is said (CONTRACT.md 3).
'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const START = JSON.parse(atob(process.argv.find((a) => a.startsWith('--wc=')).slice(5)));      // {desk, chat, version, rights}
const put = (func, ...args) => contextBridge.executeInMainWorld({ func, args });

// The Desk's own page: window.desktopClient.
const desktopClient = function(send, version, give, hasRights) {
'use strict';
const {freeze, defineProperty, create} = Object, {parse, stringify} = JSON, P = Promise, isArray = Array.isArray;
const listeners = create(null), last = create(null);
const say = (name, ...args) => { send(name, stringify(args)); };
const run = (fn, value) => { try { fn(value); } catch (_) {} };
const later = (fn, value) => { P.resolve().then(() => run(fn, value)); };
const names = ['helper', 'open', 'visible', 'update', 'key', 'open-link', 'web', 'support', 'rights', 'download', 'report', 'frame'], waits = (name) => name === 'open' || name === 'open-link';
const kept = {download: [], report: []};      // that came before the page listened: every one, not only the last
function fire(name, value) { const all = listeners[name] || []; for (const fn of [...all]) run(fn, value); return all.length; }
function on(name, fn) {
  if (!names.includes(name) || typeof fn !== 'function') return;
  (listeners[name] || (listeners[name] = [])).push(fn);
  if (kept[name]) for (const v of kept[name].splice(0)) later(fn, v);
  if (name in last) { later(fn, last[name]); if (waits(name)) delete last[name]; }
}
let helper = null, locks = [];
// Whether the Desk's own part has the keyboard after a key of the switcher or the command box (KeyHold in core.js).
const field = () => { const a = document.activeElement; return !!a && a.tagName === 'INPUT' && !!a.closest('dialog:modal'); };
const taken = (id) => { if (id) say('keyTaken', id); };
const held = ({n, box, key, text, id}) => {
  // Not here (the engine's own print window), or a question or the box itself is open: nothing will open now.
  const free = !document.hasFocus() || (box && key && !!document.querySelector('dialog:modal'));
  if (key) { if (document.hasFocus()) fire('key', id ? freeze({key, id}) : key); else taken(id); }
  if (free) return say('held', n, 'free');
  if (!box) { const a = document.activeElement; return say('held', n, a && a.tagName === 'IFRAME' ? 'page' : 'desk'); }
  const until = performance.now() + 1500;
  const look = () => {
    if (!field()) { if (performance.now() < until) setTimeout(look, 10); return; }
    if (text) document.execCommand('insertText', false, text);
    say('held', n, 'box');
  };
  look();
};
const covers = new Map();
const take = (name, value) => {
  if (name === 'cover') { const done = covers.get(value.seq); covers.delete(value.seq); if (done) done(value.ok === true); return; }
  if (name === 'answer') { const {n, ...said} = value, done = asks.get(n); asks.delete(n); if (done) done(freeze(said)); return; }
  if (name === 'helper') { helper = value ? freeze(value) : null; value = undefined; }
  if (name === 'update') last.update = value;
  if (name === 'hold') { held(value); return; }
  // The engine's own print window or picker has the keyboard: the Desk does not get it, and the page does not hang.
  if (name === 'key' && !document.hasFocus() && value !== 'ctrl-up' && value !== 'cancel') return taken(value && value.id);
  if (name === 'locked') { const done = locks.shift(); if (done) done(freeze(value)); return; }
  if (fire(name, value)) return;
  if (waits(name)) last[name] = value; else if (kept[name]) kept[name].push(value);
};
// Calls that the app answers: {ok: true} or {ok: false, code}.
const asks = new Map();
let asked = 0;
const answered = (go) => new P((done) => { const n = ++asked; asks.set(n, done); go(n); });
// Above an outside website only once the page is drawn as it is to be seen there: it hides itself, then calls. A call after this one takes its place.
let lift = 0;
const over = (on) => {
  const mine = ++lift;
  if (on !== true) return answered((n) => say('web.over', n, false));
  return new P((done) => {
    let went = false;
    const go = () => { if (went) return; went = true; done(mine === lift ? answered((n) => say('web.over', n, true)) : freeze({ok: false, code: 'not_now'})); };
    requestAnimationFrame(() => requestAnimationFrame(go));
    setTimeout(go, 200);
  });
};
// A file goes beside the text, as bytes.
const web = freeze({
  sites: (list) => say('web.sites', isArray(list) ? list : []),
  open: (id) => answered((n) => say('web.open', n, String(id).slice(0, 200))),
  show: () => say('web.show'),
  hide: () => say('web.hide'),
  over,
  tab: (id) => say('web.tab', String(id).slice(0, 200)),
  answered: (what) => { const {id, state} = what || {}; say('web.answered', String(id), String(state)); },
  mark: (what) => { const {name, strength, now} = what || {}; say('web.mark', what ? {name, strength, now} : null); },
  give: (file) => {
    const {name, blob} = file || {}, no = freeze({ok: false, code: 'no_file'});
    return blob instanceof Blob ? blob.arrayBuffer().then((bytes) => answered((n) => give(n, String(name || ''), bytes)), () => no) : P.resolve(no);
  },
});
const support = freeze({
  open: (id) => say('support.open', id),
  cover: (what) => new P((done) => { const {seq, all, boxes} = what || {}; if (covers.has(seq)) covers.get(seq)(false); covers.set(seq, done); say('support.cover', {seq, all, boxes}); }),
  close: () => say('support.close'),
  on: (name, fn) => on(name === 'support' ? name : '', fn),
});
// Full rights in the sign-in service, in this window. No address goes with it: the program knows it.
const rights = freeze({
  open: (id) => answered((n) => say('rights.open', n, String(id).slice(0, 200))),
  time: (id, left) => say('rights.time', String(id).slice(0, 200), left === null || left === undefined ? null : left),
  close: (id) => say('rights.close', String(id).slice(0, 200)),
  show: () => say('rights.show'),
  hide: () => say('rights.hide'),
  on: (name, fn) => on(name === 'rights' ? name : '', fn),
});
const api = {
  version, on, can: freeze(['lock', 'keys-1225', 'web', 'support', 'over-web', 'put-away', 'report', ...(hasRights ? ['full-rights'] : [])]), ...(hasRights ? {rights} : {}),
  report: (what) => answered((n) => say('report', n, what)),
  web: freeze({...web, on: (name, fn) => on(name === 'web' ? name : '', fn)}), support,
  helper: () => helper,
  notify: (kind, count) => say('notify', kind, count),
  call: (what) => { const {name, room, left} = what || {}; say('call', what ? {name: String(name).slice(0, 200), room: room === true, left} : null); },
  unsaved: (list) => say('unsaved', isArray(list) ? list : []),
  keepOffline: (inbox, tasks) => say('keepOffline', inbox || [], tasks || []),
  signedOut: () => say('signedOut'),
  look: (name, dark) => say('look', String(name).slice(0, 20), dark === true),
  escaped: (used) => say('escaped', used !== false),
  putAway: () => say('putAway'),
  restartForUpdate: () => say('restartForUpdate'),
  lock: () => new P((done) => { locks.push(done); say('lock'); }),
};
defineProperty(window, 'desktopClient', {value: freeze(api), enumerable: true, writable: false, configurable: false});
// What the Desk's own page says to its client: that it answers a key with an id, and each answer (CONTRACT.md 9). Never a frame: its window is another one.
window.addEventListener('message', (e) => {
  const d = e.data;
  if (e.source !== window || e.origin !== location.origin || !d || d.source !== 'desk') return;
  if (d.type === 'hello' && isArray(d.can) && d.can.includes('key-taken')) say('takesKeys');
  if (d.type === 'key-taken' && typeof d.id === 'string') taken(d.id);
});
say('hello');
return (name, json, bytes) => {
  const value = parse(json);
  if (bytes) value.blob = new Blob([bytes]);
  take(name, value);
};
};

// In every frame: one window, so no video in a small window of its own.
const noVideoWindow = function() {
delete HTMLVideoElement.prototype.requestPictureInPicture;
Object.defineProperty(Document.prototype, 'pictureInPictureEnabled', {value: false, enumerable: true});
};

// In every frame: a click on a link that opens in the running Desk instead goes there as a new window's address would. The app
// would take the same link when it starts to load, but only after the engine has asked whether to leave what is not saved.
// taken(address, whether it would take the Desk's place)
const links = function(taken) {
'use strict';
const {apply} = Reflect, open = window.open, top = window === window.top, app = !top && window.parent === window.top;
addEventListener('click', (e) => {
  if (e.defaultPrevented || !e.isTrusted || e.button || e.ctrlKey || e.shiftKey || e.altKey || e.metaKey) return;
  const a = e.composedPath().find((n) => n instanceof HTMLAnchorElement || n instanceof HTMLAreaElement);
  if (!a || !a.href || a.hasAttribute('download')) return;
  const base = document.querySelector('base[target]'), target = String(a.target || base && base.target || '_self').toLowerCase();
  const whole = target === '_top' || (target === '_parent' ? top || app : target === '_self' && top), to = String(a.href);
  if (!whole && !(app && target === '_self')) return;
  if (top && to.includes('#') && to.split('#')[0] === location.href.split('#')[0]) return;      // a place in this page
  if (!taken(to, whole)) return;
  e.preventDefault();
  apply(open, window, [to, '_blank']);
});
};

// In every frame of the Desk's own origin. There is one window, so the business system's "new window to print from" is a frame
// nobody sees, and the engine's print shows what is in it. What the app opens elsewhere (a link in the Desk, a file) gives such a
// page something in the window's place, or it would ask for pop-ups.
const windows = function() {
'use strict';
const open = window.open, {apply} = Reflect, {create, freeze} = Object, PRINT = /^\/printview(?=[?#]|$)/;
let sheet = null;
const drop = () => { if (sheet) sheet.remove(); sheet = null; };
function paper(to) {
  drop();
  const frame = sheet = document.createElement('iframe');
  frame.setAttribute('aria-hidden', 'true');
  frame.tabIndex = -1;
  frame.style.cssText = 'position:fixed;left:-20000px;top:0;width:1100px;height:800px;border:0;visibility:hidden';
  (document.body || document.documentElement).append(frame);
  const w = frame.contentWindow;
  let printed = /[?&]trigger_print=1/.test(to);      // that page prints itself
  if (!to) { const print = w.print; w.print = () => { printed = true; apply(print, w, []); }; }
  frame.addEventListener('load', () => {
    let at = '';
    try { at = w.location.href; } catch (_) { return; }
    // The page sent its new window on. One that is written into has the address of the page that writes.
    if (!to && at !== 'about:blank' && at.split('#')[0] !== self.location.href.split('#')[0]) { drop(); window.open(at); return; }
    if (!w.document.body || !w.document.body.childNodes.length) return;
    setTimeout(() => { if (sheet === frame && !printed) w.print(); }, 500);      // its pictures and letters
  });
  if (to) frame.src = to;
  return w;
}
window.open = {open(url, name, ...more) {
  const to = url === undefined || url === null ? '' : String(url);
  const there = name && (/^_(self|parent|top)$/i.test(name) || [...document.querySelectorAll('iframe')].some((f) => f.name === name));
  if (!there) {
    if (to === '' || to === 'about:blank') return paper('');
    try { const u = new URL(to, document.baseURI); if (u.origin === self.origin && PRINT.test(u.pathname)) return paper(u.href); } catch (_) {}
  }
  const made = apply(open, window, [to, name, ...more]);
  return made || freeze({closed: false, close() {}, focus() {}, blur() {}, postMessage() {}, location: create(null), document: null});
}}.open;
};

// In every frame of chat_site: calls go over the private network only, so the way to the call server that the node on this PC opens
// takes the place of the page's own list. The list may come after the connection (LiveKit gives its own later), and our way may
// change when the node starts again: then what is open gets the new one.
const calls = function(ask, runs) {
'use strict';
const Real = window.RTCPeerConnection;
if (!Real) return null;
const {apply, construct, defineProperty, getOwnPropertyDescriptor} = Reflect, {create, freeze} = Object, Ref = WeakRef;
const proto = Real.prototype, set = proto.setConfiguration, get = proto.getConfiguration;
const state = getOwnPropertyDescriptor(proto, 'signalingState').get;
let ours = null, open = [], beat = 0;
const again = setInterval, enough = clearInterval, how = getOwnPropertyDescriptor(proto, 'connectionState');
// Each second while a call runs, so that the window is not put away by a key in the middle of it.
const look = () => {
  if (open.some((r) => { const c = r.deref(); return !!c && !!how && ['connecting', 'connected', 'disconnected'].includes(apply(how.get, c, [])); })) runs();
  open = open.filter((r) => { const c = r.deref(); return !!c && apply(state, c, []) !== 'closed'; });
  if (!open.length) { enough(beat); beat = 0; }
};
const add = (c) => {
  if (c === undefined || c === null) c = {};
  if (typeof c !== 'object' && typeof c !== 'function') return c;      // the engine says what is wrong with it
  return create(c, {iceServers: {value: ours ? [ours] : [], enumerable: true}});
};
defineProperty(proto, 'setConfiguration', {value: function setConfiguration(configuration) { return apply(set, this, [add(configuration)]); },
  enumerable: true, writable: true, configurable: true});
const Ours = new Proxy(Real, {construct(target, args, as) {
  const made = construct(target, [add(args[0]), ...args.slice(1)], as);
  open = open.filter((r) => r.deref());
  open.push(new Ref(made));
  if (!beat) beat = again(look, 1000);
  return made;
}});
defineProperty(proto, 'constructor', {value: Ours, enumerable: false, writable: true, configurable: true});
for (const name of ['RTCPeerConnection', 'webkitRTCPeerConnection'])
  if (window[name]) defineProperty(window, name, {value: Ours, enumerable: false, writable: true, configurable: true});
ask();
return (port, password) => {
  ours = port ? freeze({urls: 'turn:127.0.0.1:' + port + '?transport=tcp', username: 'wc', credential: password}) : null;
  if (!ours) return;
  for (const r of open) {
    const c = r.deref();
    try { if (c && apply(state, c, []) !== 'closed') apply(set, c, [add(apply(get, c, []))]); } catch (_) {}
  }
};
};

// In every frame of chat_site: says each second that a whole screen is being shared, and once that it no longer is. What the page does with the picture
// is not seen; a page that goes round this has the block, not the pause.
const shares = function(says) {
'use strict';
const all = window.MediaDevices && MediaDevices.prototype, real = all && all.getDisplayMedia;
if (!real) return;
const {apply, getOwnPropertyDescriptor} = Reflect, T = MediaStreamTrack.prototype, state = getOwnPropertyDescriptor(T, 'readyState').get;
const settings = T.getSettings, tracks = MediaStream.prototype.getVideoTracks, again = setInterval, enough = clearInterval;
let live = [], timer = 0;
const look = () => {
  const left = [];
  for (let i = 0; i < live.length; i++) if (apply(state, live[i], []) === 'live') left[left.length] = live[i];
  live = left;
  says(live.length > 0);
  if (!live.length) { enough(timer); timer = 0; }
};
all.getDisplayMedia = {getDisplayMedia(...a) {
  const asked = apply(real, this, a);
  asked.then((stream) => {
    const track = apply(tracks, stream, [])[0];
    if (!track || apply(settings, track, []).displaySurface !== 'monitor') return;
    live[live.length] = track;
    look();
    if (!timer) timer = again(look, 1000);
  }, () => {});
  return asked;
}}.getDisplayMedia;
};

// While Windows asks for a passkey the app must not load the sign-in page again.
put((says) => {
  const all = navigator.credentials;
  if (!all) return;
  for (const name of ['get', 'create']) {
    const was = all[name].bind(all);
    all[name] = (o) => {
      if (!o || !o.publicKey || o.mediation === 'conditional') return was(o);
      says(true);
      return was(o).finally(() => says(false));
    };
  }
}, (open) => ipcRenderer.send('wc-passkey', open));
// On the sign-in service's own page only, and only while the app says so: its question for a passkey, which starts by itself, waits until the person
// presses "Show QR" in our part (src/phone.js). Everything else there, and every other page, is as it was.
const holds = function(asked) {
'use strict';
  const all = navigator.credentials;
  if (!all) return null;
  const {apply} = Reflect, P = Promise, get = all.get, mine = Object.getOwnPropertyDescriptor(all, 'get');
  let waiting = [], passes = false;
  all.get = (o) => {
    if (passes || !o || !o.publicKey || o.mediation === 'conditional') return apply(get, all, [o]);
    return new P((done, no) => {
      const one = () => apply(get, all, [o]).then(done, no), stop = o.signal;
      if (stop) {
        if (stop.aborted) return no(stop.reason);
        stop.addEventListener('abort', () => { waiting = waiting.filter((w) => w !== one); no(stop.reason); }, {once: true});
      }
      waiting.push(one);
      asked();
    });
  };
  return () => { passes = true; if (mine) Object.defineProperty(all, 'get', mine); else delete all.get; for (const one of waiting.splice(0)) one(); };
};
if (process.isMainFrame && START.signin && self.origin === START.signin && ipcRenderer.sendSync('wc-phone-holds') === true) {
  const pass = put(holds, () => ipcRenderer.send('wc-phone-asked'));
  if (pass) ipcRenderer.on('wc-phone', () => pass());
}
// What pages keep for this window alone ends with the sign-in it was made in: a page that starts after a sign-out finds nothing of before.
try {
  const turn = String(ipcRenderer.sendSync('wc-turn')), before = sessionStorage.getItem('wc-turn');
  if (before !== null && before !== turn) sessionStorage.clear();
  const mark = () => { try { sessionStorage.setItem('wc-turn', turn); } catch (_) { /* full */ } };
  mark();
  addEventListener('pagehide', mark);      // a page may have emptied it itself
} catch (_) { /* a frame without an origin has none */ }
put(noVideoWindow);
put(links, (to, whole) => ipcRenderer.sendSync('wc-taken', to, whole) === true);
if (self.origin === START.desk) {
  put(windows);
  if (process.isMainFrame) {
    const deliver = put(desktopClient, (name, json) => ipcRenderer.send('wc', name, json), START.version, (n, name, bytes) => ipcRenderer.send('wc-give', n, name, bytes), START.rights === true);
    ipcRenderer.on('wc', (e, name, json, bytes) => deliver(name, json, bytes));
    // How far down the Desk's own bar reaches: the outside websites stand below it.
    let told = 0, bar = null;
    const look = new ResizeObserver(() => tell());
    const tell = () => {
      const now = document.getElementById('ph-top');
      if (now !== bar) { if (bar) look.unobserve(bar); bar = now; if (bar) look.observe(bar); }
      const down = bar ? Math.round(bar.getBoundingClientRect().bottom) : 0;
      if (down !== told) { told = down; ipcRenderer.send('wc-bar', down); }
    };
    addEventListener('DOMContentLoaded', tell);
    setInterval(tell, 1000);
  }
}
// The origin the page really has: a frame in a sandbox has none, whatever its address says.
if (START.chat && self.origin === START.chat) {
  put(shares, (on) => ipcRenderer.send('wc-share', on));
  const take = put(calls, () => ipcRenderer.send('wc-calls'), () => ipcRenderer.send('wc-in-call'));
  if (take) ipcRenderer.on('wc-calls', (e, port, password) => take(port, password));
}
