// The Web app's own extension (P219; owner, 10 December 2026; tabs P257, owner, 15 December 2026).
//
// Windows: the Web browser shows no address bar and no tabs of Chromium's own (--app). Its first window is the tab
// strip (tabs.html, our page). Each open site has a window of its own, an app window that thinclient-web-ctl opened
// (chromium --app=SITE): the strip shows one tab per such window, and tcwindow shows only the site in front, under the
// strip; the others wait with their pages loaded. A site may open one second window, for a payment or sign-in page,
// only when its address is on the allowed list; it belongs to the site that opened it. Never a tab. Anything else that
// opens (Ctrl+N, Ctrl+T, a window to a site not on the list, a third window) is closed at once.
//
// P276 (owner, 16 December 2026): the second window is never an ordinary browser window with tabs and an address bar
// of Chromium's own: a page's link to a new window from an app window opens one, and its tab is moved into a window
// of its own without tabs. An address of the Desk (our own ERP) never opens here (the policy refuses its host): the
// strip's title asks thinclient-web-ctl to open it in the Desk. Ctrl+Tab / Ctrl+Shift+Tab open the tabs popup, most
// recently used first (28 December 2026, P198; tabswitch.js, loaded at the end of this file); they moved to the next /
// previous tab of the strip from 25 December 2026, replacing the owner's Ctrl+PageUp / Ctrl+PageDown of 20 December
// 2026 and P276's Alt+PageUp / Alt+PageDown before them ("step" is still taken). keys.js (in the sites' pages and our
// own pages) reads the keys.
//
// + tabs and "Ask admin to allow" (owner, 27 December 2026: "can we allow user to add another tab like a regular browser
// and type the url. he gets blocked msg and build a 'ask admin to allow' button so that the address and any other info
// will be shared to admin"; "yes, build the + tab and ask admin button"): the + at the end of the strip opens a tab
// "+N" with a box for an address (drawn by the strip's own page). An allowed address opens as an app window of its own
// (thinclient-web-ctl, through the strip's title), which is that tab. An address the policy refuses, typed there or
// reached by a link inside an allowed site (the top frame), shows our page (blocked.html, blocked.js) in that tab in
// place of Chromium's error page: the full address, a reason, "Ask admin to allow". The ask goes to the native helper,
// thinclient-web-ctl sends it to the ERP with the Work session's ticket, and the answer comes back the same way
// (tcask.py). Replaces the 10 December 2026 rule "no address bar".
//
// The state (which window is which site, the site in front, the last request to open a site) is kept in session
// storage, in memory: the strip draws itself from it, and the worker may be stopped and started again at any time.
// The browser's policy is the wall for where a page may go; this extension decides only which windows stay.
// Written with AI assistance (Claude).
let cfg = {hosts: [], tiles: '', sites: [], strip: '', desk: '', never: [], own: []};
let cfgText = '';
const loaded = fetch(chrome.runtime.getURL('sites.json'), {cache: 'no-store'}).then((r) => r.text())
  .then((text) => { cfgText = text; cfg = Object.assign(cfg, JSON.parse(text) || {}); }).catch(() => {});

// P374 (owner, 24 December 2026: "Saved. Thin clients use it within a minute."): the sites can change while the Web
// window is open (thinclient-settings writes sites.json again). Read it again every 30 seconds; when it changed, the
// new sites and addresses count at once, and an open page of the old tiles (tiles.html, before P257's strip) is loaded
// again so it shows them; the strip draws its tiles again by itself (tabs.js). A site's own pages are never reloaded.
// Chromium reads its policy files again by itself.
const SITES_SECONDS = 30;
function reloadSites() {
  fetch(chrome.runtime.getURL('sites.json'), {cache: 'no-store'}).then((r) => r.text()).then((text) => {
    if (!text || text === cfgText) return;
    const fresh = JSON.parse(text) || {};
    cfgText = text;
    cfg = Object.assign({hosts: [], tiles: '', sites: [], strip: '', desk: '', never: [], own: []}, fresh);
    ready.then(closeGone);
    if (!cfg.tiles) return;
    chrome.tabs.query({}, (tabs) => {
      for (const tab of tabs || []) if (tab.url && tab.url.startsWith(cfg.tiles)) chrome.tabs.reload(tab.id);
    });
  }).catch(() => {});
}
setInterval(reloadSites, SITES_SECONDS * 1000);

// A site taken off the list while its page is open closes (a review of 27 December 2026): every window of ours is
// judged by the address it shows now, not by the site it began with (a search, then a click), and a site's tab whose
// site is gone closes too. Our own page for a refused address stays (it asks for nothing by itself).
function closeGone() {
  chrome.tabs.query({}, (tabs) => {
    const now = new Map((tabs || []).map((t) => [t.id, t.url || t.pendingUrl || '']));
    for (const entry of st.tabs.slice()) {
      if (entry.tab === null || entry.tab === undefined) continue;
      const url = now.get(entry.tab);
      const gone = (!entry.plus && !known(entry.site)) ||
        (url && /^https?:/.test(url) && !allowed(url));
      if (gone) closeSite(entry.site);
    }
    if (st.second) {
      const url = now.get(st.second.tab);
      if (url && /^https?:/.test(url) && !allowed(url)) closeTab(st.second.tab);
    }
  });
}

// P374 (CONTRACT section 16): an entry of the never-allowed list covers the host and everything below it.
function never(h) { return (cfg.never || []).some((d) => h === d || h.endsWith('.' + d)); }

function stripUrl() { return cfg.strip || chrome.runtime.getURL('tabs.html'); }
function blockedPage() { return chrome.runtime.getURL('blocked.html'); }

function allowed(url) {
  try {
    if (url.startsWith(blockedPage())) return true;     // our own page for a refused address
    const u = new URL(url);
    if (u.protocol === 'file:') return !!cfg.tiles && url.startsWith(cfg.tiles.replace(/[^/]*$/, ''));
    if (u.protocol !== 'https:') return false;
    const h = u.hostname.toLowerCase();
    if (never(h)) return false;     // P374: a never-allowed host, even under a listed site's domain
    return cfg.hosts.some((d) => h === d || h.endsWith('.' + d));
  } catch (e) {
    return false;
  }
}

// The site an address belongs to: the one whose own address it starts with, else the first whose hosts cover it.
function siteFor(url) {
  const sites = cfg.sites || [];
  const exact = sites.find((s) => s.url && url.startsWith(s.url));
  if (exact) return exact.id;
  try {
    const h = new URL(url).hostname.toLowerCase();
    const s = sites.find((x) => (x.hosts || []).some((d) => h === d || h.endsWith('.' + d)));
    return s ? s.id : null;
  } catch (e) {
    return null;
  }
}

function known(site) { return (cfg.sites || []).some((s) => s.id === site); }
function isPlus(site) { return /^\+[0-9]{1,6}$/.test(site || ''); }

// st.tabs: [{site, win, tab}] in the order they were opened (win null while the site's window is on its way);
// st.active: the site in front ('' : the tiles); st.second: {win, tab, site}; st.open: {site, seq}, the last request
// to open a site, which tcwindow reads from the strip's title and hands to thinclient-web-ctl.
// st.desk: {seq, path}, the last address of the Desk a page here tried to open (P276), for thinclient-web-ctl.
// st.sw: how many times Ctrl+Tab here asked to go to the Desk (20 December 2026), for thinclient-web-ctl (the title).
// st.up: how many times Ctrl was let go here after Ctrl+` (28 December 2026), for thinclient-web-ctl (the title's eighth
// word): the Desk then hears the release, also when the Web window was not hidden yet.
// st.word: {seq, word}, the last Alt+Space ("commands") or Alt+Home ("home") here while the Desk takes them
// (28 December 2026), for thinclient-web-ctl (the title's ninth word), which tells the Desk.
// st.typed: {seq, text}, the letters typed in a Web window after Alt+Space before the Desk's box had the keyboard
// (keys.js, 28 December 2026; CONTRACT section 9), for thinclient-web-ctl (the title's tenth word), which hands them to
// the Desk's command box (text '' when none: one for each Alt+Space); cleared after TYPED_KEEP_MS, as st.addr, and
// when this worker starts (a timer lost with the worker; a session that ended); st.tseq numbers them. Never logged.
// 27 December 2026: a + tab is {site: '+N', win, tab, plus: true, view, text, url, host}: view 'box' (the address box),
// 'blocked' (our page, drawn by the strip while the tab has no window) or '' (its own window); st.nplus numbers them;
// st.addr: {seq, tab, url}, the last allowed address typed there, for thinclient-web-ctl (the title); st.pages: {tab id:
// address}, the last page each tab showed (for "the page it came from"), in memory only.
let st = {strip: null, tabs: [], active: '', second: null, open: null, seq: 0, desk: null, dseq: 0, sw: 0,
          nplus: 0, addr: null, aseq: 0, pages: {}, typed: null, tseq: 0};
const waiting = new Set();   // new tabs whose address is not known yet

function save() { chrome.storage.session.set({st}); }

const ready = loaded.then(() => new Promise((resolve) => {
  chrome.storage.session.get(['st'], (got) => {
    if (got && got.st) st = Object.assign(st, got.st);
    if (st.typed) { st.typed = null; save(); }   // 28 December 2026: letters typed earlier are never handed on later
    chrome.tabs.query({}, (tabs) => {
      const strip = (tabs || []).find((t) => (t.url || t.pendingUrl || '').startsWith(stripUrl()));
      if (strip && !st.strip) { st.strip = {win: strip.windowId, tab: strip.id}; save(); }
      // The Web browser opens the strip before this extension is loaded, and Chromium refuses the page then
      // (ERR_BLOCKED_BY_CLIENT; Chromium 156 in the virtual PC, 15 December 2026): loaded once more from here.
      if (strip && !/^tcweb-tabs /.test(strip.title || '')) reloadStrip(strip);
      resolve();
    });
  });
}));

let stripLoads = 0;
function reloadStrip(tab) {
  if (stripLoads >= 5) return;      // at most five times per start of this worker
  stripLoads += 1;
  chrome.tabs.update(tab.id, {url: tab.url || tab.pendingUrl || stripUrl()}, () => void chrome.runtime.lastError);
}

function closeTab(id) {
  waiting.delete(id);
  navForget(id);
  chrome.tabs.remove(id, () => void chrome.runtime.lastError);
}

function entryOf(win) { return st.tabs.find((t) => t.win === win); }

function activate(site) {
  if (site && !st.tabs.some((t) => t.site === site)) return;
  if (st.active !== site) { st.active = site; save(); }
}

// The site after the one that went away (or before it, or the tiles).
function neighbour(index) {
  const next = st.tabs[index] || st.tabs[index - 1];
  return next ? next.site : '';
}

function forget(site) {
  const i = st.tabs.findIndex((t) => t.site === site);
  if (i < 0) return;
  const [gone] = st.tabs.splice(i, 1);
  if (gone.tab !== null && gone.tab !== undefined) navForget(gone.tab);
  if (st.second && st.second.site === site) { navForget(st.second.tab); st.second = null; }
  if (st.active === site) st.active = neighbour(i);
  save();
}

function requestOpen(site) {
  if (!known(site)) return;
  const there = st.tabs.find((t) => t.site === site);
  if (!there) {
    st.tabs.push({site, win: null, tab: null});
    st.seq += 1;
    st.open = {site, seq: st.seq};
  }
  st.active = site;
  save();
}

// P276: an address of the Desk goes to the Desk (through the strip's title); never opened here.
function deskPath(url) {
  if (!cfg.desk || !url) return '';
  try {
    const u = new URL(url);
    if (u.origin !== cfg.desk) return '';
    if (deskCommand(u)) return '';         // Frappe's ?cmd= runs a server method: never opened (review, 27 December 2026)
    const path = u.pathname + u.search + u.hash;
    return path.length <= 2000 ? path : '';
  } catch (e) {
    return '';
  }
}

let lastDesk = {path: '', at: 0};
// An address of the Desk's own site that carries a `cmd` parameter (in any case), in its query or its fragment.
function deskCommand(u) {
  const keys = [...u.searchParams.keys()].concat([...new URLSearchParams(u.hash.replace(/^#/, '').split('?').pop())
    .keys()]);
  return keys.some((k) => k.toLowerCase() === 'cmd');
}

// An address of the Desk's site that may not open anywhere (it carries `cmd`): its window or tab simply closes or goes
// back, with no page of ours and no ask.
function deskRefused(url) {
  if (!cfg.desk || !url) return false;
  try {
    const u = new URL(url);
    return u.origin === cfg.desk && deskCommand(u);
  } catch (e) {
    return false;
  }
}

function toDesk(url) {
  const path = deskPath(url);
  if (!path) return false;
  // one request per address: a refused page is reported both as its new address and as its error
  const now = Date.now();
  if (lastDesk.path === path && now - lastDesk.at < 5000) return true;
  lastDesk = {path, at: now};
  st.dseq = (st.dseq || 0) + 1;
  const seq = st.dseq;
  st.desk = {seq, path};
  save();
  setTimeout(() => ready.then(() => {           // read by then; the strip's title stays short (review, 27 December 2026)
    if (st.desk && st.desk.seq === seq) { st.desk = null; save(); }
  }), ADDR_KEEP_MS);
  return true;
}

// Ctrl+PageUp / Ctrl+PageDown (P276's Alt keys until 20 December 2026): the previous / next tab of the strip (the tiles, then the open sites), round.
function step(by) {
  const order = [''].concat(st.tabs.map((t) => t.site));
  const at = Math.max(0, order.indexOf(st.active || ''));
  activate(order[(at + by + order.length) % order.length]);
}

function closeSite(site) {
  const there = st.tabs.find((t) => t.site === site);
  if (!there) return;
  const wins = [there.win, st.second && st.second.site === site ? st.second.win : null].filter((w) => w !== null);
  forget(site);
  for (const w of wins) chrome.windows.remove(w, () => void chrome.runtime.lastError);
}

// 27 December 2026: the window of an address typed in a + tab: the oldest + tab waiting for a window with the same host.
function plusWaiting(url) {
  const host = hostOf(url);
  return st.tabs.find((t) => t.plus && t.win === null && t.view === '' && t.host && t.host === host);
}

// A + tab waiting for its window whose address was refused after all (an `allowed` answer before this thin client's
// list has the site; review of 27 December 2026): our page comes back in that tab, never an empty tab.
function plusRefused(url) {
  const entry = plusWaiting(url);
  if (entry) { entry.view = 'blocked'; save(); }
}

// The strip's title asks thinclient-web-ctl for a + tab's window (st.addr). The ask is cleared after ADDR_KEEP_MS (the
// title stays short); a window that has not come within PLUS_WAIT_MS (the browser not running, the address refused)
// gives the tab our page back.
const ADDR_KEEP_MS = 5000;
const PLUS_WAIT_MS = 15000;
function askWindow(entry) {
  st.aseq = (st.aseq || 0) + 1;
  const seq = st.aseq;
  st.addr = {seq, tab: entry.site, url: entry.url};
  setTimeout(() => ready.then(() => {
    if (st.addr && st.addr.seq === seq) { st.addr = null; save(); }
  }), ADDR_KEEP_MS);
  setTimeout(() => ready.then(() => {
    const now = st.tabs.find((t) => t.site === entry.site && t.plus);
    if (now && now.win === null && now.view === '' && now.url === entry.url) { now.view = 'blocked'; save(); }
  }), PLUS_WAIT_MS);
}

// 28 December 2026: the letters typed after Alt+Space (keys.js {cmd: 'typed'}), only while the Desk takes the keys of
// 28 December: a text of 0 to TYPED_MAX characters without control characters ('' : Alt+Space, then nothing typed). The title carries them for TYPED_KEEP_MS.
const TYPED_MAX = 100;
const TYPED_KEEP_MS = 5000;
function typedOk(text) {
  return typeof text === 'string' && text.length <= TYPED_MAX &&
    !/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/.test(text);
}
function deskTyped(text) {
  st.tseq = (st.tseq || 0) + 1;
  const seq = st.tseq;
  st.typed = {seq, text};
  save();
  setTimeout(() => ready.then(() => {
    if (st.typed && st.typed.seq === seq) { st.typed = null; save(); }
  }), TYPED_KEEP_MS);
}

function adopt(tab, url, type) {
  const typed = type === 'app' ? plusWaiting(url) : null;
  if (typed) {
    Object.assign(typed, {win: tab.windowId, tab: tab.id});
    st.active = typed.site;
    save();
    return;
  }
  const site = siteFor(url);
  if (!site || type !== 'app') {
    // Not one of thinclient-web-ctl's site windows (an address handed over as a plain tab): closed; a site's address
    // becomes a request to open it as a tab of its own.
    closeTab(tab.id);
    if (site) requestOpen(site);
    return;
  }
  const there = st.tabs.find((t) => t.site === site);
  if (there && there.win !== null && there.win !== tab.windowId) {   // already open: the new window goes
    closeTab(tab.id);
    activate(site);
    return;
  }
  if (there) Object.assign(there, {win: tab.windowId, tab: tab.id});
  else st.tabs.push({site, win: tab.windowId, tab: tab.id});
  st.active = site;
  save();
}

function decide(tab, given) {
  let url = given;
  if (st.strip && (tab.id === st.strip.tab)) return;
  if (st.tabs.some((t) => t.tab === tab.id) || (st.second && tab.id === st.second.tab)) return;
  if (toDesk(url) || deskRefused(url)) { closeTab(tab.id); return; }   // P276: our own ERP opens in the Desk
  if (url && url.startsWith(stripUrl())) {
    if (!st.strip) { st.strip = {win: tab.windowId, tab: tab.id}; save(); } else closeTab(tab.id);   // one strip
    return;
  }
  // No page opened it and it has no address of its own (Ctrl+N, Ctrl+Shift+N, Ctrl+T, from any window): closed now.
  if (tab.openerTabId === undefined && (!url || url === 'about:blank' || !allowed(url))) {
    if (url && url !== 'about:blank') plusRefused(url);   // a + tab's address the list does not have (yet): our page
    closeTab(tab.id);
    return;
  }
  if (!url || url === 'about:blank') { waiting.add(tab.id); return; }   // its address comes with the next update
  waiting.delete(tab.id);
  const via = openerEntry0(tab) && fromSearch(pageOf(openerEntry0(tab).tab)) ? searchTarget(url) : '';
  if (via && (toDesk(via) || deskRefused(via))) { closeTab(tab.id); return; }      // a result that is our Desk: it opens there
  if (via) {                     // a search result through DuckDuckGo's redirect: the result's address in that window
    url = via;
    if (allowed(via)) chrome.tabs.update(tab.id, {url: via}, () => void chrome.runtime.lastError);
  }
  const openerEntry = tab.openerTabId === undefined ? null : st.tabs.find((t) => t.tab === tab.openerTabId);
  if (!allowed(url) && openerEntry && !st.second && !deskPath(url)) {
    // 27 December 2026: a link of a site (or a + tab's page) to a new window with a refused address: that window shows
    // our page (it becomes the site's second window, as any window a site opens)
    url = showBlocked(tab.id, url, pageOf(openerEntry.tab));
  }
  if (!allowed(url)) { plusRefused(url); closeTab(tab.id); tellBlocked(url, true); return; }   // P374
  if (tab.openerTabId === undefined) {
    // From outside: thinclient-web-ctl opened a site (the Desk's menu, or a tile or tab of the strip).
    chrome.windows.get(tab.windowId, {populate: true}, (w) => {
      if (chrome.runtime.lastError || !w) return;
      adopt(tab, url, w.type);
    });
    return;
  }
  if (st.second) { closeTab(tab.id); return; }   // one second window at most
  const opener = st.tabs.find((t) => t.tab === tab.openerTabId);
  const site = opener ? opener.site : st.active;
  chrome.windows.get(tab.windowId, {populate: true}, (w) => {
    if (chrome.runtime.lastError || !w) return;
    if (!entryOf(w.id) && !(st.strip && w.id === st.strip.win) && w.tabs.length === 1 && w.type !== 'normal') {
      st.second = {win: w.id, tab: tab.id, site};
      save();
      return;
    }
    // A tab inside an existing window, or alone in an ordinary browser window (tabs and an address bar; P276): it moves
    // into a window of its own without them (never a tab).
    chrome.windows.create({tabId: tab.id, type: 'popup', focused: true}, (nw) => {
      if (chrome.runtime.lastError || !nw) { closeTab(tab.id); return; }
      st.second = {win: nw.id, tab: tab.id, site};
      save();
    });
  });
}

chrome.tabs.onCreated.addListener((tab) => ready.then(() => decide(tab, tab.pendingUrl || tab.url)));
chrome.tabs.onUpdated.addListener((tabId, change, tab) => ready.then(() => {
  if (waiting.has(tabId) && change.url) decide(tab, change.url);
  else if (change.url && tabId !== (st.strip && st.strip.tab) && toDesk(change.url)) {
    // P276: a site's page went to an address of the Desk: it opens in the Desk; the page here goes back
    chrome.tabs.goBack(tabId, () => void chrome.runtime.lastError);
    return;
  }
  // The second window may only stay on the allowed sites (27 December 2026: a refused address shows our page there).
  if (st.second && tabId === st.second.tab && change.url && change.url !== 'about:blank' && !allowed(change.url)) {
    if (deskPath(change.url)) closeTab(tabId);
    else showBlocked(tabId, change.url, fromFor(tabId));
  }
  // A + tab's window: its name is its page's host.
  const typed = change.url && st.tabs.find((t) => t.plus && t.tab === tabId);
  if (typed && /^https?:/.test(change.url) && typed.host !== hostOf(change.url)) { typed.host = hostOf(change.url); save(); }
}));
chrome.windows.onRemoved.addListener((id) => ready.then(() => {
  if (st.strip && id === st.strip.win) {
    // The strip closed (Ctrl+W in it): the Web app ends, as when its last window closed (thinclient-web-ctl wipes).
    st.strip = null;
    save();
    chrome.windows.getAll({}, (all) => {
      for (const w of all || []) chrome.windows.remove(w.id, () => void chrome.runtime.lastError);
    });
    return;
  }
  if (st.second && id === st.second.win) {
    navForget(st.second.tab);
    st.second = null;
    save();
    return;
  }
  const entry = entryOf(id);
  if (entry) forget(entry.site);
}));
// A site's window came to the front (tcwindow focused it: the Desk's menu, or the person clicked in it): its tab is
// the one in front.
chrome.windows.onFocusChanged.addListener((id) => ready.then(() => {
  if (id === chrome.windows.WINDOW_ID_NONE) return;
  const entry = entryOf(id);
  if (entry) activate(entry.site);
  else if (st.second && id === st.second.win) activate(st.second.site);
}));

// The strip's requests (only our own pages can send them).
// P310 (owner, 20 December 2026: lend the PC's Bluetooth to the desk whose website asks for a passkey, the same way as
// for our own sign-in): a site's ask (bluetooth.js, the same file as the consent extension's) goes to the one native
// helper this browser may start (thinclient-web-bt-host), which asks the desk. No helper or no answer: "none", and the
// passkey prompt opens at once. An ask from a frame inside the page: the agreed text is drawn in the top frame.
function askBluetooth(ask, sender, reply) {
  chrome.runtime.sendNativeMessage('in.unformat.thinclient_webbt', {type: 'bluetooth', ask}, (answer) => {
    void chrome.runtime.lastError;
    const got = answer && typeof answer.state === 'string' ? answer : {type: 'bluetooth', state: 'none'};
    if (sender.frameId && sender.tab) {
      const state = ask === 'done' ? '' : got.state;
      chrome.tabs.sendMessage(sender.tab.id, {type: 'bluetooth-show', state}, {frameId: 0},
        () => void chrome.runtime.lastError);
    }
    reply(got);
  });
}

// P198 (owner, 27 December 2026: six colour themes; 28 December 2026: "i need the same look in both places"): the person's
// colour and mode, a name and light or dark, which thinclient-web-ctl wrote from the Desk's own page (tclook.py), read
// from the native helper when this worker starts and when our page comes to the front or is shown ({cmd: 'look'}, from
// look.js), and at most once a minute besides (each read starts the helper, so no faster: review of 28 December 2026);
// kept in session storage as `look` for our pages (colours.css holds the values). colour '' is the default. An answer
// not of that shape changes nothing.
// 28 December 2026: the same answer says whether the Desk's page takes Alt+Space and Alt+Home (desk.json, its hello
// named "keys-1228"); keys.js asks for it ({cmd: 'desk-words'}) when a page loads and at every focus.
// 1 January 2027 (tcfrozen.py): and whether the Desk answers key-taken ("taken"): only then keys.js takes Ctrl+Shift+`;
// read again when keys.js asks and the last read is older than DESK_FRESH_MS (a new Desk page, the sign-in, a
// reconnect: thinclient-web-ctl writes desk.json at each change), the answer after the read.
const LOOK_SECONDS = 60;
const DESK_FRESH_MS = 5000;
let lookText = '';
let deskWords = false;
let deskTaken = false;
let lookAt = 0;
function readLook(done) {
  lookAt = Date.now();
  chrome.runtime.sendNativeMessage('in.unformat.thinclient_webbt', {type: 'look'}, (a) => {
    void chrome.runtime.lastError;
    if (a && a.type === 'look') deskWords = a.keys === true;   // 28 December 2026: the Desk takes Alt+Space, Alt+Home
    if (a && a.type === 'look') deskTaken = a.taken === true;  // 1 January 2027: the Desk answers key-taken
    if (typeof done === 'function') done();
    if (!a || a.type !== 'look' || typeof a.colour !== 'string' || !/^[a-z]{0,20}$/.test(a.colour) ||
        typeof a.dark !== 'boolean') return;
    const look = {colour: a.colour, dark: a.dark};
    const text = JSON.stringify(look);
    if (text === lookText) return;
    lookText = text;
    chrome.storage.session.set({look});
  });
}
readLook();
setInterval(readLook, LOOK_SECONDS * 1000);

const OWN_PAGE_CMDS = new Set(['ask', 'go', 'new', 'box', 'open-allowed', 'blocked-cancel', 'blocked-back', 'look',
                               'nav']);
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (sender.id !== chrome.runtime.id || !msg || typeof msg !== 'object') return false;
  // the + tab and the ask: only from our own pages (the strip, our page for a refused address), never from a script
  // in a site's page (review of 27 December 2026)
  const ownPage = typeof sender.url === 'string' && sender.url.startsWith(chrome.runtime.getURL(''));
  if (OWN_PAGE_CMDS.has(msg.cmd) && !ownPage) {
    reply({ok: false});
    return false;
  }
  if (msg.type === 'bluetooth') {   // P310
    if (!sender.tab || (msg.ask !== 'want' && msg.ask !== 'done')) { reply(null); return false; }
    askBluetooth(msg.ask, sender, reply);
    return true;   // the answer comes later
  }
  if (msg.cmd === 'look') {       // P198: our page came to the front: the colour read now
    readLook();
    reply({ok: true});
    return false;
  }
  if (msg.cmd === 'desk-words') {  // 28 December 2026: keys.js, in any frame: whether to take Alt+Space and Alt+Home
    if (Date.now() - lookAt > DESK_FRESH_MS) {   // 1 January 2027: read anew first (above)
      readLook(() => reply(deskTaken ? {on: deskWords, taken: true} : {on: deskWords}));
      return true;
    }
    reply(deskTaken ? {on: deskWords, taken: true} : {on: deskWords});
    return false;
  }
  if (msg.cmd === 'ask') {        // 27 December 2026: "Ask admin to allow" on our page (blocked.js)
    askAdmin(msg, reply);
    return true;                 // the answer comes later
  }
  if (FILE_CMDS.has(msg.cmd)) {   // P374: files.js in a site's page
    ready.then(() => reply(fileMessage(msg, sender)));
    return true;
  }
  ready.then(() => {
    if (msg.cmd === 'activate' && (msg.site === '' || st.tabs.some((t) => t.site === msg.site))) activate(msg.site);
    else if (msg.cmd === 'open' && typeof msg.site === 'string') requestOpen(msg.site);
    else if (msg.cmd === 'close' && typeof msg.site === 'string') closeSite(msg.site);
    else if (msg.cmd === 'step' && (msg.by === 1 || msg.by === -1)) step(msg.by);   // Ctrl+Shift+Tab / Ctrl+Tab
    else if (msg.cmd === 'to-desk') { st.sw = (st.sw || 0) + 1; save(); }   // Ctrl+`: to the Desk (thinclient-web-ctl)
    else if (msg.cmd === 'ctrl-up') { st.up = (st.up || 0) + 1; save(); }   // Ctrl let go after Ctrl+` (28 Dec 2026)
    else if (msg.cmd === 'desk-word' && (msg.word === 'app-previous' ? deskTaken :      // Ctrl+Shift+` (1 Jan 2027)
             deskWords && (msg.word === 'commands' || msg.word === 'home'))) {
      st.word = {seq: ((st.word && st.word.seq) || 0) + 1, word: msg.word}; save();   // Alt+Space, Alt+Home (28 Dec)
    }
    else if (msg.cmd === 'typed' && deskWords && typedOk(msg.text)) deskTyped(msg.text);   // after Alt+Space (28 Dec)
    else if (msg.cmd === 'new') newPlus();                                        // the + (27 December 2026)
    else if (msg.cmd === 'go' && typeof msg.site === 'string') { reply(go(msg.site, msg.text)); return; }
    else if (msg.cmd === 'box' && typeof msg.site === 'string') toBox(msg.site);  // Cancel on our page in the strip
    else if (msg.cmd === 'open-allowed' && typeof msg.site === 'string') openAllowed(msg.site);
    else if (msg.cmd === 'blocked-cancel' && sender.tab) cancelBlocked(sender.tab.id);
    else if (msg.cmd === 'blocked-back' && sender.tab) backBlocked(sender.tab.id);
    else if (msg.cmd === 'nav' && typeof msg.site === 'string' &&
             ['back', 'forward', 'reload', 'stop'].includes(msg.act)) navigate(msg.site, msg.act);   // 28 December 2026
    reply({ok: true});
  });
  return true;
});

// A page the Web app may not open (blocked by its policy): a site's window goes back, or to the site's own address;
// any other window closes. At most three times a minute, so a site that keeps leading to a refused page never loops.
// P198 (owner, 25 December 2026; the way out now that Alt+F4 does nothing): only the top frame counts (a refused frame
// inside a page closes nothing). A tab that never showed an allowed page closes: a site's tab (opened from the Desk's
// menu) with its site, and the Desk is told; a site's second window too, silently (a site opened it, not the Desk).
// A tab that already showed a page goes back instead (the second window too, which closed before). The strip is never
// closed. The Desk hears of it as it hears of any address of the Desk: BLOCKED_PATH is handed over through the strip's
// title (st.desk), thinclient-web-ctl brings the Desk to the front and hands the path to the kiosk browser, whose
// extension never loads it: it tells the Desk ({source: 'thinclient', type: 'blocked'}, when the Desk announced
// "blocked"; the Desk shows "That page is not allowed on this thin client.").
// Changed on 27 December 2026 (owner: "yes, build the + tab and ask admin button"): a + tab, a site's tab that already
// showed a page and a site's second window show our page for the refused address (showBlocked) instead of going back or
// closing, and the Desk is not told; what is left above holds for an address of the Desk, a site's tab that never showed
// a page and any other window.
const BLOCKED_PATH = '/.thinclient/blocked';   // the consent extension's mark (consent-extension/background.js)
const SHOWN_MAX = 100;                         // tabs remembered as having shown a page; the oldest are dropped
chrome.webNavigation.onCommitted.addListener((e) => ready.then(() => {
  if (e.frameId !== 0 || !/^(https|file):/.test(e.url || '')) return;
  const list = (st.shown || []).filter((id) => id !== e.tabId);
  list.push(e.tabId);
  st.shown = list.slice(-SHOWN_MAX);
  // 27 December 2026: the page this tab shows, the "page it came from" when a link of it leads to a refused address
  const pages = {};
  for (const id of st.shown) if ((st.pages || {})[id]) pages[id] = st.pages[id];
  if (allowed(e.url)) pages[e.tabId] = e.url;     // never a refused address (its error page commits too)
  st.pages = pages;
  save();
}));

// P374 (owner, 26 December 2026; CONTRACT section 16): what the Desk is told, on the same way: the consent mark with a
// fragment (never sent to the Desk's server) that carries one message, {type: 'blocked', host} (the host name only, never
// a path), {type: 'upload-off', site}, {type: 'download-off', site}, {type: 'uploaded', site, name, size} or
// {type: 'download', site, name, size} (a finished download a site may make; the file's name only, never a path). The consent
// extension reads it and posts it to the Desk's page; the Desk shows the texts. One message per DESK_GAP_MS, so each
// reaches the strip's title; the same message again within DESK_SAME_MS is sent once.
const DESK_GAP_MS = 1200;
const DESK_SAME_MS = 10000;
const DESK_QUEUE_MAX = 20;
const NAME_MAX = 120;          // characters of a file name (the Desk address handed over stays under 2000 bytes)
const deskQueue = [];
const deskSent = new Map();    // message key -> when
let deskBusy = false;

function deskMessage(fields) {
  if (!cfg.desk) return;
  const key = JSON.stringify(fields);
  const now = Date.now();
  if (now - (deskSent.get(key) || 0) < DESK_SAME_MS) return;
  deskSent.set(key, now);
  if (deskSent.size > 200) deskSent.delete(deskSent.keys().next().value);
  if (deskQueue.length >= DESK_QUEUE_MAX) return;
  deskQueue.push(BLOCKED_PATH + '#' + new URLSearchParams(fields).toString());
  nextDesk();
}

function nextDesk() {
  if (deskBusy || !deskQueue.length) return;
  deskBusy = true;
  st.dseq = (st.dseq || 0) + 1;
  st.desk = {seq: st.dseq, path: deskQueue.shift()};
  save();
  setTimeout(() => { deskBusy = false; nextDesk(); }, DESK_GAP_MS);
}

function hostOf(url) {
  try {
    let u = new URL(url);
    if (u.protocol === 'blob:') u = new URL(u.pathname);
    return /^(https?|wss?):$/.test(u.protocol) ? u.hostname.toLowerCase() : '';
  } catch (e) {
    return '';
  }
}

// A page that is not allowed: the host only, a name (never an address of this or the office network). `extra`: a case
// the Desk was not told of before P374 (a page that went back, a site's second window, a page's new window); the
// consent extension passes it on only to a Desk that announced the new types, so today's Desk shows what it showed
// before (only a site's tab that closed).
function tellBlocked(url, extra) {
  const host = hostOf(url);
  if (!host || !host.includes('.') || /^[0-9.]+$/.test(host) || host.includes(':') || deskPath(url)) return;
  deskMessage(extra ? {type: 'blocked', host, extra: '1'} : {type: 'blocked', host});
}

function tellDeskBlocked(url, extra) {
  if (url && hostOf(url)) tellBlocked(url, extra);
  else if (!extra) deskMessage({type: 'blocked'});
}

const backs = new Map();
function withinThree(tabId) {
  const now = Date.now();
  const recent = (backs.get(tabId) || []).filter((t) => now - t < 60000);
  if (recent.length >= 3) return false;
  recent.push(now);
  backs.set(tabId, recent);
  return true;
}
chrome.webNavigation.onErrorOccurred.addListener((e) => ready.then(() => {
  if (e.frameId !== 0) return;
  if (st.strip && e.tabId === st.strip.tab) {     // the strip is never closed here; refused at the start: again
    if (e.error === 'net::ERR_BLOCKED_BY_CLIENT') setTimeout(() => reloadStrip({id: e.tabId, url: e.url}), 300);
    return;
  }
  if (e.error !== 'net::ERR_BLOCKED_BY_ADMINISTRATOR') return;
  if (deskRefused(e.url)) {                // a Desk address with `cmd`: back, or closed; nothing else
    chrome.tabs.goBack(e.tabId, () => { if (chrome.runtime.lastError) closeTab(e.tabId); });
    return;
  }
  const handed = toDesk(e.url);      // P276: refused because it is the Desk's: it opens in the Desk
  const wasShown = (st.shown || []).includes(e.tabId);
  const entry = st.tabs.find((t) => t.tab === e.tabId);
  const second = !!st.second && e.tabId === st.second.tab;
  if (!handed && (entry || second) && searchRedirect(e.url) && fromSearch(fromFor(e.tabId))) {
    // a search result through DuckDuckGo's redirect: the result's address, through the list; a redirect without a
    // usable address (another scheme, none at all) is not followed: back to the results
    const target = searchTarget(e.url);
    if (target) followTarget(e.tabId, target);
    else chrome.tabs.goBack(e.tabId, () => void chrome.runtime.lastError);
    return;
  }
  // 27 December 2026: our page in that tab, in place of Chromium's error page: a + tab's window, a site's tab that
  // showed a page (a link inside the site), a site's second window. The Desk is not told (the person asks here).
  if (!handed && ((entry && (entry.plus || wasShown)) || second)) {
    showBlocked(e.tabId, e.url, fromFor(e.tabId));
    return;
  }
  // P374: the Desk hears of every refused page with its host (it may let the person ask for the site); every case but
  // a site's tab that closes (the one told before) is marked extra.
  if (!handed) tellDeskBlocked(e.url, !(entry && !wasShown));
  if (!entry) {
    if (st.second && e.tabId === st.second.tab && wasShown && withinThree(e.tabId)) {
      chrome.tabs.goBack(e.tabId, () => { if (chrome.runtime.lastError) closeTab(e.tabId); });
      return;
    }
    closeTab(e.tabId);
    return;
  }
  if (!wasShown) {
    closeSite(entry.site);
    return;
  }
  if (!withinThree(e.tabId)) return;
  chrome.tabs.goBack(e.tabId, () => {
    const site = (cfg.sites || []).find((s) => s.id === entry.site);
    if (chrome.runtime.lastError && site) chrome.tabs.update(e.tabId, {url: site.url});
  });
}));

// P374 (owner, 24 December 2026: "if the site is blocked on user for want of dependent site, its captured and shown on
// admin panel so admin can add it", then "go"): an address a listed site's own page asked for (a picture, a script, a
// frame, a connection) and the browser's policy refused (net::ERR_BLOCKED_BY_ADMINISTRATOR) is counted here: the
// address's host name, the site, how many times and when, nothing else (no path, no page, no person). Never a page the
// person typed or followed (main_frame), never a request from a page that is not the site's own (another host). The
// person sees nothing new. Every BLOCKED_SECONDS the counts go to the one native helper (thinclient-web-bt-host), which
// leaves them for thinclient-web-ctl; the ERP's page "Web sites on thin clients" shows them to the admin.
const BLOCKED_SECONDS = 30;
const BLOCKED_MAX = 200;           // addresses counted between two hand-overs; more are dropped
const blocked = new Map();         // "site host" -> {site, host, count, last}

function httpsHost(url) {
  try {
    const u = new URL(url);
    return (u.protocol === 'https:' || u.protocol === 'wss:') ? u.hostname.toLowerCase() : '';
  } catch (e) {
    return '';
  }
}

function siteCovers(site, host) {
  const s = (cfg.sites || []).find((x) => x.id === site);
  return !!s && (s.hosts || []).some((d) => host === d || host.endsWith('.' + d));
}

// The site whose window (or second window) the request came from, or ''.
function siteOfTab(tabId) {
  const entry = st.tabs.find((t) => t.tab === tabId);
  if (entry) return entry.site;
  return st.second && st.second.tab === tabId ? st.second.site : '';
}

function noteBlocked(d) {
  if (d.error !== 'net::ERR_BLOCKED_BY_ADMINISTRATOR' || d.type === 'main_frame' || d.tabId < 0) return;
  const site = siteOfTab(d.tabId);
  const from = httpsHost(d.initiator || d.documentUrl || '');
  if (!site || !from || !siteCovers(site, from)) return;      // only the listed site's own page
  const host = httpsHost(d.url);
  if (!host || !host.includes('.') || /^[0-9.]+$/.test(host) || host.includes(':')) return;   // names, no addresses
  // the search's small pictures (external-content.duckduckgo.com) and its counter (duckduckgo.com/t/) are not on the
  // list and are not websites anyone asked for: never reported
  if (host === 'duckduckgo.com' || host.endsWith('.duckduckgo.com')) return;
  if (allowed('https://' + host) || deskPath(d.url)) return;  // allowed after all, or our own Desk (P276)
  const key = site + ' ' + host;
  const got = blocked.get(key);
  if (got) { got.count += 1; got.last = Math.floor(Date.now() / 1000); return; }
  if (blocked.size >= BLOCKED_MAX) return;
  blocked.set(key, {site, host, count: 1, last: Math.floor(Date.now() / 1000)});
}

chrome.webRequest.onErrorOccurred.addListener((d) => ready.then(() => noteBlocked(d)), {urls: ['<all_urls>']});

setInterval(() => {
  if (!blocked.size) return;
  const items = Array.from(blocked.values());
  blocked.clear();
  chrome.runtime.sendNativeMessage('in.unformat.thinclient_webbt', {type: 'blocked', items}, () => void chrome.runtime.lastError);
}, BLOCKED_SECONDS * 1000);

// P374 (owner, 26 December 2026: "sites already on the list keep upload and download on"; CONTRACT section 16): uploads
// and downloads per site. sites.json gives each site `upload` and `download` (thinclient-settings, from
// web.upload_sites and web.download_sites: an absent key means on for every listed site, a list only the sites in it);
// anything else counts as off. The window's site decides (its tab, else the site whose hosts cover its address).
//   uploads: files.js in every frame of a site's page (the file chooser, a file dropped, a file pasted), and the policy
//            for the File System Access pickers and the async clipboard (FileSystemReadBlockedForUrls,
//            ClipboardBlockedForUrls);
//   downloads: here, every download is checked before it gets its name and cancelled when its site may not download
//            ("save page" too, when Chromium makes it a download); Ctrl+S in files.js; printing is off for every site
//            (PrintingEnabled false), so there is no print to PDF; the File System Access save picker by the policy
//            (FileSystemWriteBlockedForUrls); and while no site may download, the policy refuses every download
//            (DownloadRestrictions 3) and thinclient-web-ctl deletes what lands anyway.
// The Desk is told: upload-off and download-off with the site, uploaded with the site, the file's name and its size,
// and download the same way once a download a site may make has finished (CONTRACT section 16: the Desk records it).
const FILE_CMDS = new Set(['files', 'upload-off', 'download-off', 'uploaded']);

function siteOf(id) { return (cfg.sites || []).find((s) => s.id === id) || null; }

function filesFor(sender) {
  const tab = sender.tab;
  const id = (tab && siteOfTab(tab.id)) || siteFor((tab && tab.url) || sender.url || '') || '';
  const s = siteOf(id);
  return {site: s ? s.id : '', upload: !!s && s.upload === true, download: !!s && s.download === true};
}

function cleanName(name) {
  if (typeof name !== 'string') return '';
  const base = name.split(/[\\/]/).pop().replace(/[\u0000-\u001f\u007f]/g, '').trim();
  return Array.from(base).slice(0, NAME_MAX).join('');
}

function fileMessage(msg, sender) {
  const may = filesFor(sender);
  if (msg.cmd === 'files') return may;
  if (!may.site) return may;
  if (msg.cmd === 'upload-off' && !may.upload) deskMessage({type: 'upload-off', site: may.site});
  else if (msg.cmd === 'download-off' && !may.download) deskMessage({type: 'download-off', site: may.site});
  else if (msg.cmd === 'uploaded' && may.upload && Array.isArray(msg.files)) {
    for (const f of msg.files.slice(0, 10)) {
      const name = cleanName(f && f.name);
      const size = f && Number.isSafeInteger(f.size) && f.size >= 0 ? f.size : -1;
      if (name && size >= 0) deskMessage({type: 'uploaded', site: may.site, name, size: String(size)});
    }
  }
  return may;
}

// A download's site: the page it came from (its referrer), else its own address (a blob: address carries its page's
// origin), else the site in front (a data: address). Allowed when one of those sites may download.
function downloadSites(item) {
  const cover = (host) => (cfg.sites || []).filter((s) => (s.hosts || []).some((d) => host === d || host.endsWith('.' + d)));
  for (const url of [item.referrer, item.finalUrl, item.url]) {
    const host = hostOf(url || '');
    const found = host ? cover(host) : [];
    if (found.length) return found;
  }
  const front = siteOf(st.active);
  return front ? [front] : [];
}

const refused = new Set();     // downloads already cancelled (both listeners may see one)
function checkDownload(item) {
  if (!item || refused.has(item.id)) return true;
  const sites = downloadSites(item);
  if (sites.some((s) => s.download === true)) return true;
  refused.add(item.id);
  if (refused.size > 500) refused.delete(refused.values().next().value);
  chrome.downloads.cancel(item.id, () => {
    void chrome.runtime.lastError;
    chrome.downloads.erase({id: item.id}, () => void chrome.runtime.lastError);
  });
  if (sites.length) deskMessage({type: 'download-off', site: sites[0].id});
  return false;
}

if (chrome.downloads) {
  // Before the file gets its name (Chromium waits for suggest), so a refused download never lands under its name.
  chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
    ready.then(() => { checkDownload(item); suggest(); });
    return true;
  });
  chrome.downloads.onCreated.addListener((item) => ready.then(() => checkDownload(item)));
  // A finished download: the Desk records it (one message per file; none for a refused one, which never finishes).
  chrome.downloads.onChanged.addListener((delta) => {
    if (!delta || !delta.state || delta.state.current !== 'complete' || refused.has(delta.id)) return;
    ready.then(() => chrome.downloads.search({id: delta.id}, (items) => {
      void chrome.runtime.lastError;
      const item = items && items[0];
      if (item) tellDownloaded(item);
    }));
  });
}

function tellDownloaded(item) {
  const site = downloadSites(item).find((s) => s.download === true);
  const name = cleanName(item.filename);
  const size = [item.fileSize, item.totalBytes, item.bytesReceived].find((n) => Number.isSafeInteger(n) && n >= 0);
  if (site && name && size !== undefined) deskMessage({type: 'download', site: site.id, name, size: String(size)});
}

// ---------- + tabs and "Ask admin to allow" (owner, 27 December 2026) ----------
const ADDRESS_MAX = 2000;          // characters of an address (CONTRACT section 16)
const ASK_WAIT_SECONDS = 20;       // how long our page waits for the ERP's answer (owner, 27 December 2026, "go")
const PLUS_MAX = 20;               // + tabs open at once

function pageOf(tabId) {
  const page = (st.pages || {})[tabId];
  return typeof page === 'string' && /^https:/.test(page) ? page : '';
}

// The page a link to a refused address came from: the tab's own last page, or for a second window that showed none,
// its site's page.
function fromFor(tabId) {
  const own = pageOf(tabId);
  if (own || !st.second || st.second.tab !== tabId) return withoutWords(own);
  const opener = st.tabs.find((t) => t.site === st.second.site);
  return opener ? withoutWords(pageOf(opener.tab)) : '';
}

// A DuckDuckGo page (the results, the search form) in an ask: its host alone, never the words searched for (as the
// Windows client: "https://html.duckduckgo.com/").
function withoutWords(page) {
  const h = hostOf(page || '');
  return h && (h === 'duckduckgo.com' || h.endsWith('.duckduckgo.com')) ? 'https://' + h + '/' : page;
}

// What the person typed, as an address: https:// when there is no scheme; only http and https, a host with a dot, no
// user name or password, at most ADDRESS_MAX characters, the part after # dropped. '' when it is not such an address
// (readTyped tells words from neither).
function typedUrl(text) {
  const r = readTyped(text);
  return r.kind === 'address' ? r.url : '';
}

function newPlus() {
  if (st.tabs.filter((t) => t.plus).length >= PLUS_MAX) return;
  st.nplus = (st.nplus || 0) + 1;
  const site = '+' + st.nplus;
  st.tabs.push({site, win: null, tab: null, plus: true, view: 'box', text: '', url: '', host: ''});
  st.active = site;
  save();
}

// 27 December 2026 (owner: "lets go with 'a' / when she type gst portal, load the duckduckgo results automatically
// with gst portal as the string"; it replaced "go with c", no search): words that are not an address open DuckDuckGo's
// light results page in that tab, only while the list this thin client receives has it (the ERP adds it as a default
// entry the administrator can remove). The words are never written to a log (thinclient-web-ctl logs the host only).
const SEARCH_URL = 'https://html.duckduckgo.com/html/';
const SEARCH_WORDS_MAX = 200;      // characters of words searched for (as the Windows client)
// What is typed in the box, read the same way by both clients (the shared table of 27 December 2026, kept with the
// Windows client; tests/test_thinclient_web_plustab.py TYPED): {kind: 'address', url}, {kind: 'search', words} or
// {kind: 'no'} ("This is not a website address. Check it and try again."). Never an address and never sent to the
// search, as they would carry something of ours outside (coordinator, 27 December 2026): another scheme
// (`javascript:`, `file:`, `data:`, `mailto:`, `ftp:`, ...), a user name or name@host, an IP address (v4, v6),
// localhost, our own names (the Desk and every host the settings name: sites.json `own`), private network names,
// paths of this machine or the office network (`C:\`, `\\server`, `/etc`, `//server`), and a path under one of our
// own names' first label or a machine's usual name (`erp/app`, `desk/files`, `server/share`, `nas/files`), one of our
// own names' first label alone ("erp", "Desk"; "desk lamp", "server", "printer price" are words). One word with a slash
// ("TDS/TCS", "24/7", "printers/scanners") is words.
// The shared table's `private`: a private name only after a dot ("nas.lan") or directly before a slash ("lan/x"); alone
// they are everyday words and are searched ("home loan rates"), except localhost; an entry with a dot (home.arpa) is
// one of them alone too.
const PRIVATE_SUFFIXES = ['localhost', 'local', 'localdomain', 'internal', 'intranet', 'private', 'lan', 'home', 'corp',
  'home.arpa', 'ts.net'];
const SCHEMES = ['http', 'https', 'javascript', 'vbscript', 'data', 'file', 'filesystem', 'blob', 'mailto', 'tel', 'sms',
  'ftp', 'ftps', 'sftp', 'ssh', 'smb', 'nfs', 'git', 'ldap', 'telnet', 'ws', 'wss', 'chrome', 'chrome-extension',
  'chrome-untrusted', 'devtools', 'edge', 'about', 'view-source', 'intent', 'jar', 'ms-settings'];
const DOTS = /[\u3002\uff0e\uff61]/g;   // full stops of other scripts count as dots, as in a host name

function ipLike(word) {
  const w = word.replace(/^\[/, '').replace(/\](:[0-9]*)?([/?#].*)?$/, '');
  const v4 = /^([0-9]{1,3}(\.[0-9]{1,3}){3})(:[0-9]*)?([/?#].*)?$/.exec(w);                          // v4
  if (v4) return v4[1].split('.').every((n) => Number(n) <= 255);
  if (/^[0-9a-f:.]*::[0-9a-f:.]*(%[0-9a-z]+)?$/i.test(w)) return true;                               // v6 with ::
  return /^[0-9a-f]{1,4}(:[0-9a-f]{1,4}){7}(%[0-9a-z]+)?$/i.test(w);                                 // v6, 8 groups
}

// The first label of each of our own names ("erp" of erp.example.com), and a machine's usual names: a word that starts
// with one of them and a slash is a path of ours or of the office network ("erp/app", "server/share").
const MACHINE_WORDS = ['server', 'nas', 'share', 'fileserver', 'printer', 'router', 'storage', 'backup', 'host', 'pc'];   // only before a slash (the shared table)

function isOurLabel(head) {
  const own = [hostOf(cfg.desk || '')].concat(Array.isArray(cfg.own) ? cfg.own : []);
  return own.some((d) => typeof d === 'string' && d && d.toLowerCase().split('.')[0] === head);
}

function ourLabel(word) {
  const head = String(word || '').split('/')[0].toLowerCase();
  if (!head || !String(word).includes('/')) return false;
  // a machine's name with a number after it ("server1", "nas-2") counts as the name itself
  return isOurLabel(head) || MACHINE_WORDS.includes(head.replace(/-?[0-9]+$/, '')) || PRIVATE_SUFFIXES.includes(head);
}

function ourName(host) {
  const h = String(host || '').toLowerCase().replace(DOTS, '.').replace(/\.+$/, '');
  if (!h) return false;
  if (h === 'localhost' || PRIVATE_SUFFIXES.some((x) => h.endsWith('.' + x) || (x.includes('.') && h === x))) {
    return true;
  }
  const own = [hostOf(cfg.desk || '')].concat(Array.isArray(cfg.own) ? cfg.own : []);
  return own.some((d) => typeof d === 'string' && d && (h === d.toLowerCase() || h.endsWith('.' + d.toLowerCase())));
}

function schemeOf(w) {
  const m = /^([a-z][a-z0-9+.-]*):/i.exec(w);
  if (!m) return '';
  return SCHEMES.includes(m[1].toLowerCase()) || w.slice(m[0].length).startsWith('//') ? m[1].toLowerCase() : '';
}

// One word of words: may it go to the search?
function wordOk(raw) {
  const w = raw.replace(/^[(\[<"'`{]+/, '').replace(/[)\]>"'`},;!?.]+$/, '');
  if (!w) return true;
  if (w.includes('\\') || /[^@]@[^@]/.test(w) || schemeOf(w)) return false;
  if (w.length > 1 && w.startsWith('/')) return false;
  if (ipLike(w) || ourLabel(w)) return false;
  return !ourName(w.split(/[/?#]/)[0].replace(/:[0-9]*$/, ''));
}

// The address it is, or null (not an address, or one that is refused here: neither address nor words).
function addressOf(t) {
  let u;
  try { u = new URL(t); } catch (e) { return null; }
  if ((u.protocol !== 'https:' && u.protocol !== 'http:') || !u.hostname || u.username || u.password) return null;
  const h = u.hostname;
  if (!/^[a-z0-9.-]+$/.test(h) || /^[0-9.]+$/.test(h) || !h.includes('.')) return null;
  // a full address of the Desk opens in the Desk, as a link from a site does (P276; coordinator with the Windows
  // client, 27 December 2026); our other names are refused
  if (ourName(h) && !(cfg.desk && u.origin === cfg.desk && !deskCommand(u))) return null;
  u.hash = '';
  return u.href.length <= ADDRESS_MAX ? u.href : null;
}

function search(raw) {
  const words = raw.replace(/\s+/g, ' ').trim();
  return words.length <= SEARCH_WORDS_MAX ? {kind: 'search', words} : {kind: 'no'};
}

// Words that carry one of our names or a private address anywhere, with anything attached ("site:erp.example.com x",
// "x=erp.example.com", "erp.example.com's", "ip=192.0.2.20", "files:server/share"): never searched (a review of
// 27 December 2026, with the Windows client). Invisible characters are taken out before this (readTyped).
const IPV4_IN = /(^|[^0-9.])([0-9]{1,3}(\.[0-9]{1,3}){3})(?![0-9])/g;
function ipv4In(t) {
  return [...t.matchAll(IPV4_IN)].some((m) => m[2].split('.').every((n) => Number(n) <= 255));
}
const IPV6_IN = /(^|[^0-9a-z])[0-9a-f]{0,4}::[0-9a-f:.]*|(^|[^0-9a-z:])[0-9a-f]{1,4}(:[0-9a-f]{1,4}){7}(?![0-9a-z])/i;
function escapeRe(x) { return x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }
function carriesOurs(text) {
  const t = text.toLowerCase().replace(DOTS, '.');
  const own = [hostOf(cfg.desk || '')].concat(Array.isArray(cfg.own) ? cfg.own : [])
    .filter((d) => typeof d === 'string' && d).map((d) => d.toLowerCase());
  if (own.some((d) => new RegExp('(^|[^a-z0-9])' + escapeRe(d) + '(?![a-z0-9])').test(t))) return true;
  const labels = own.map((d) => d.split('.')[0]).concat(PRIVATE_SUFFIXES);
  if (labels.some((l) => new RegExp('(^|[^a-z0-9-])' + escapeRe(l) + '/').test(t))) return true;
  if (MACHINE_WORDS.some((l) => new RegExp('(^|[^a-z0-9-])' + escapeRe(l) + '(-?[0-9]+)?/').test(t))) return true;
  // a path anywhere: a word that begins with "/" and goes on ("/etc/hosts", "//server/share"), or a drive ("C:/x")
  if (/(^|\s)\/[^\s]/.test(t) || /(^|[^a-z0-9])[a-z]:\//.test(t)) return true;
  if (/(^|[^a-z0-9-])localhost(?![a-z0-9-])/.test(t)) return true;
  if (PRIVATE_SUFFIXES.some((x) => new RegExp('[a-z0-9-]\\.' + escapeRe(x) + '(?![a-z0-9-])').test(t))) return true;
  if (PRIVATE_SUFFIXES.some((x) => x.includes('.') && new RegExp('(^|[^a-z0-9])' + escapeRe(x) + '(?![a-z0-9])').test(t))) {
    return true;
  }
  return ipv4In(t) || IPV6_IN.test(t);
}

// Quotes of every kind (straight, curly, angle, apostrophes, backticks): the checks run once more without them, so
// '"server"/share' or 'erp."example".com' are refused as their plain forms are (the shared table).
const QUOTES = /["'`\u00b4\u2018\u2019\u201a\u201b\u201c\u201d\u201e\u201f\u00ab\u00bb\u2039\u203a]/g;
function readTyped(text) {
  const first = readTypedOnce(text);
  if (first.kind === 'no' || typeof text !== 'string' || !QUOTES.test(text)) return first;
  QUOTES.lastIndex = 0;
  return readTypedOnce(text.replace(QUOTES, '')).kind === 'no' ? {kind: 'no'} : first;
}

function readTypedOnce(text) {
  // invisible characters (Unicode's "format" characters, such as a zero-width space) are taken out first; the joiners
  // that some scripts need (U+200C, U+200D) stay in the words searched for, never in what is checked
  const kept = typeof text === 'string' ? text.replace(/(?![\u200c\u200d])\p{Cf}/gu, '').trim() : '';
  const raw = kept.replace(/[\u200c\u200d]/g, '');
  if (!raw) return {kind: 'no'};
  const t = raw.normalize('NFKC');
  if (/[\u0000-\u001f\u007f]/.test(raw.replace(/[\t\n\r]/g, ' '))) return {kind: 'no'};
  if (t.startsWith('/')) return {kind: 'no'};        // a path ("/etc/hosts", "//server/share", "/ share")
  if (!/\s/.test(t)) {
    const scheme = schemeOf(t);
    if (scheme) {
      const url = scheme === 'http' || scheme === 'https' ? addressOf(t) : null;
      return url ? {kind: 'address', url} : {kind: 'no'};
    }
    const hostPart = t.split(/[/?#]/)[0];
    if (/^[(\[<"'`{]/.test(t) || ipLike(t) || hostPart.includes('@') || hostPart.includes('\\')) {
      return wordOk(t) && !carriesOurs(t) ? search(kept) : {kind: 'no'};
    }
    // one of our names alone ("erp", "Desk"; a machine's name alone is words); another scheme ("x:...")
    if (isOurLabel(t.toLowerCase())) return {kind: 'no'};
    if (/^[a-z][a-z0-9+.-]*:/i.test(t) && !hostPart.replace(/:[0-9]*$/, '').includes('.')) return {kind: 'no'};
    if (hostPart.replace(/:[0-9]*$/, '').replace(DOTS, '.').includes('.')) {
      const url = addressOf('https://' + t.replace(DOTS, '.'));
      return url ? {kind: 'address', url} : {kind: 'no'};
    }
  }
  return t.split(/\s+/).every(wordOk) && !carriesOurs(t) ? search(kept) : {kind: 'no'};
}

// The results page for the words, or '' (not words, the search not on the list, or too long).
function searchUrl(text) {
  const r = readTyped(text);
  if (r.kind !== 'search') return '';
  const url = SEARCH_URL + '?q=' + encodeURIComponent(r.words);
  return url.length <= ADDRESS_MAX && allowed(url) ? url : '';
}

// A result's address behind DuckDuckGo's own redirect (https://duckduckgo.com/l/?uddg=<address>): only that path, only
// http and https, decoded once (URLSearchParams), no user name or password. '' for anything else.
function searchRedirect(url) {
  try {
    const u = new URL(url);
    const h = u.hostname.toLowerCase();
    return u.protocol === 'https:' && !u.port && (h === 'duckduckgo.com' || h === 'html.duckduckgo.com') &&
      u.pathname === '/l/';
  } catch (e) {
    return false;
  }
}

// Only a link of the search page itself counts as a result (as the Windows client).
function fromSearch(page) { return hostOf(page || '') === 'html.duckduckgo.com'; }
function openerEntry0(tab) { return tab.openerTabId === undefined ? null : st.tabs.find((t) => t.tab === tab.openerTabId); }

function searchTarget(url) {
  try {
    if (!searchRedirect(url)) return '';
    const u = new URL(url);
    const all = u.searchParams.getAll('uddg');      // decoded once; exactly one, as the Windows client
    if (all.length !== 1 || !/^https?:\/\//i.test(all[0]) || all[0].length > ADDRESS_MAX) return '';
    const target = all[0];
    const v = new URL(target);
    if ((v.protocol !== 'https:' && v.protocol !== 'http:') || !v.hostname || v.username || v.password) return '';
    return v.href.length <= ADDRESS_MAX ? v.href : '';
  } catch (e) {
    return '';
  }
}

// A result's address in that tab: through the list as any address (our page when it is not on it).
function followTarget(tabId, target) {
  if (toDesk(target) || deskRefused(target)) {                 // our own Desk: it opens there, as any link to it (review, 27 December 2026)
    chrome.tabs.goBack(tabId, () => void chrome.runtime.lastError);
    return;
  }
  if (allowed(target)) chrome.tabs.update(tabId, {url: target}, () => void chrome.runtime.lastError);
  else showBlocked(tabId, target, fromFor(tabId));
}

// Enter in a + tab's box: an allowed address opens as the tab's own window; a refused one shows our page in the tab; an
// address of the Desk opens in the Desk (P276); words open the search's results (when the list has it); anything else
// leaves the box as it is (with TEXTS.notReadable under it).
function go(site, text) {
  const entry = st.tabs.find((t) => t.site === site && t.plus);
  if (!entry || entry.win !== null) return {ok: false};
  const url = typedUrl(text);       // a full address of the Desk goes to the Desk below; our other names are neither
  if (!url) {
    const search = searchUrl(text);
    if (!search) return {ok: false};
    Object.assign(entry, {text: '', url: search, host: hostOf(search), view: ''});   // the words are kept nowhere else
    askWindow(entry);
    save();
    return {ok: true};
  }
  if (toDesk(url)) return {ok: true};
  Object.assign(entry, {text: String(text).slice(0, ADDRESS_MAX), url, host: hostOf(url)});
  if (allowed(url)) {
    entry.view = '';
    askWindow(entry);
  } else {
    entry.view = 'blocked';
  }
  save();
  return {ok: true};
}

// The ERP answered `allowed` (allowed meanwhile, as the Desk does): the + tab opens its address, even before this
// thin client's list has it (the browser's policy stays the wall: until the new list arrives, our page comes back).
function openAllowed(site) {
  const entry = st.tabs.find((t) => t.site === site && t.plus && t.win === null && t.view === 'blocked');
  if (!entry || !typedUrl(entry.url)) return;
  entry.view = '';
  askWindow(entry);
  save();
}

function toBox(site) {
  const entry = st.tabs.find((t) => t.site === site && t.plus && t.win === null);
  if (entry) { entry.view = 'box'; save(); }
}

// Our page for a refused address in a tab: the full address and the page it came from travel in its fragment (never
// sent anywhere; blocked.js reads them). Returns the page's address. One update per tab and address within 3 seconds
// (the new address and the error both report it).
const lastBlocked = new Map();
function blockedUrl(url, from) {
  const q = new URLSearchParams({u: String(url).slice(0, ADDRESS_MAX)});
  if (from) q.set('f', String(from).slice(0, ADDRESS_MAX));
  return blockedPage() + '#' + q.toString();
}

function showBlocked(tabId, url, from) {
  const page = blockedUrl(url, from);
  const was = lastBlocked.get(tabId);
  const now = Date.now();
  if (!(was && was.page === page && now - was.at < 3000)) {
    lastBlocked.set(tabId, {page, at: now});
    if (lastBlocked.size > 100) lastBlocked.delete(lastBlocked.keys().next().value);
    chrome.tabs.update(tabId, {url: page}, () => void chrome.runtime.lastError);
  }
  return page;
}

// Cancel on our page with no page to go back to: the tab closes (a + tab, a site's tab with its site, the second
// window).
function cancelBlocked(tabId) {
  const entry = st.tabs.find((t) => t.tab === tabId);
  if (entry) closeSite(entry.site);
  else if (st.second && st.second.tab === tabId) closeTab(tabId);
}

// "Back" on our page (owner, 27 December 2026, "go"): the website the tab showed before; none: as Cancel.
function backBlocked(tabId) {
  const page = pageOf(tabId);
  if (page) chrome.tabs.update(tabId, {url: page}, () => void chrome.runtime.lastError);
  else cancelBlocked(tabId);
}

function askId() {
  const b = new Uint8Array(8);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

// "Ask admin to allow": to the native helper, then its answer, asked for every second (tcask.py). The page gets
// {state}, {error} or {result: 'unknown' | 'failed' | 'unsure'}: 'failed' only when nothing was sent (no native helper,
// not an address), 'unsure' when the ask went out and no answer came within ASK_WAIT_SECONDS.
function askAdmin(msg, reply) {
  const url = withoutWords(typeof msg.url === 'string' ? msg.url.slice(0, ADDRESS_MAX) : '');
  const from = withoutWords(typeof msg.from === 'string' ? msg.from.slice(0, ADDRESS_MAX) : '');
  const reason = typeof msg.reason === 'string' ? msg.reason.slice(0, 300) : '';
  if (!/^https?:/.test(url)) { reply({result: 'failed'}); return; }
  const id = askId();
  const native = (m, cb) => chrome.runtime.sendNativeMessage('in.unformat.thinclient_webbt', m, (a) => {
    void chrome.runtime.lastError;
    cb(a);
  });
  native({type: 'ask', id, url, from_url: from || null, reason}, (a) => {
    if (!a || a.ok !== true) { reply({result: 'failed'}); return; }
    let tries = 0;
    const poll = () => native({type: 'ask-answer', id}, (b) => {
      if (b && b.answer && typeof b.answer === 'object') { reply(b.answer); return; }
      tries += 1;
      if (tries >= ASK_WAIT_SECONDS) { reply({result: 'unsure'}); return; }
      setTimeout(poll, 1000);
    });
    setTimeout(poll, 1000);
  });
}

// Back, Forward and Reload in each tab of the strip (owner, 28 December 2026: "in each tab, left: back, forward, reload
// (half circle), built like the x"; then "build all of it"; the same as the Windows client's tabs). Chromium tells an
// extension nothing of a tab's history, so this worker keeps its own picture of it from the top frame's navigations
// (st.hist: {tab id: {list: [address], at}}): a new page drops what was ahead and adds itself; a reload, a client
// redirect and the same address again take the place of the one shown; a back or forward step (Chromium marks it
// "forward_back") moves to the nearest address that matches, else by the step our own button asked for. Back is possible
// when something is behind, Forward when something is ahead. st.load: {tab id: true} while its page loads (the tab's
// status). The strip draws the buttons from both (tabs.js), for the window the person sees in that tab: the site's
// second window while it is open, else the site's own. Its requests ({cmd: 'nav', site, act}) come from our own page
// only:
// - back / forward: chrome.tabs.goBack / goForward. On our page for a refused address, Back is that page's own Back
//   (backBlocked: the website the tab showed before), and nothing when there is none.
// - reload: chrome.tabs.reload, the normal reload: a page that was the answer to a form is never sent again without
//   Chromium's own question (the browser asks before it resends a form; never a forced resend from here).
// - stop: while the page loads, the same button stops it (keys.js, in the page's top frame, calls window.stop()).
// A step that finds nothing (the picture was wrong) puts the picture right. The addresses stay in session storage, in
// memory, as st.pages does; never in a log.
const NAV_MAX = 50;            // addresses kept per tab, as Chromium keeps
const NAV_TABS_MAX = 40;       // tabs kept; the oldest (lowest id) go first
const NAV_STEP_MS = 30000;     // how long our own Back or Forward waits for its page
const navStep = new Map();     // tab id -> {by, at}: our own Back or Forward, until its page commits

function navUrl(url) {
  if (typeof url !== 'string' || !url) return '';
  if (!/^(https?|file|chrome-extension):/.test(url)) return '';   // about:blank and the like are not counted
  return url.slice(0, 2048);
}

function navNearest(h, url) {
  for (let d = 1; d < h.list.length; d++) {
    if (h.list[h.at - d] === url) return h.at - d;
    if (h.list[h.at + d] === url) return h.at + d;
  }
  return -1;
}

function navKeep(hist) {
  const ids = Object.keys(hist).map(Number).sort((a, b) => a - b);
  for (const id of ids.slice(0, Math.max(0, ids.length - NAV_TABS_MAX))) delete hist[id];
  return hist;
}

// One navigation of a tab's top frame: e from webNavigation; same: within the page (history.pushState, a #fragment).
function navNote(e, same) {
  if (e.frameId !== 0 || (st.strip && e.tabId === st.strip.tab)) return;
  const url = navUrl(e.url);
  if (!url) return;
  const q = e.transitionQualifiers || [];
  const hist = Object.assign({}, st.hist || {});
  const was = hist[e.tabId];
  const h = was && Array.isArray(was.list) && was.list.length ? {list: was.list.slice(), at: was.at} : null;
  if (!h) {
    hist[e.tabId] = {list: [url], at: 0};
  } else if (q.includes('forward_back')) {
    const asked = navStep.get(e.tabId);
    navStep.delete(e.tabId);
    const step = asked && Date.now() - asked.at < NAV_STEP_MS && h.list[h.at + asked.by] !== undefined
      ? h.at + asked.by : -1;
    let to = step >= 0 && h.list[step] === url ? step : navNearest(h, url);   // the address shown decides first
    if (to < 0) to = step >= 0 ? step : h.at;   // not found: our own step, else it stays where it is
    h.at = to;
    h.list[to] = url;
    hist[e.tabId] = h;
  } else if (e.transitionType === 'reload' || url === h.list[h.at] || (!same && q.includes('client_redirect'))) {
    h.list[h.at] = url;
    hist[e.tabId] = h;
  } else {
    h.list = h.list.slice(0, h.at + 1);
    h.list.push(url);
    if (h.list.length > NAV_MAX) h.list.shift();
    h.at = h.list.length - 1;
    hist[e.tabId] = h;
  }
  st.hist = navKeep(hist);
  save();
}

function navLoading(tabId, on) {
  if (st.strip && tabId === st.strip.tab) return;
  if (!!(st.load || {})[tabId] === on) return;
  const load = Object.assign({}, st.load || {});
  if (on) load[tabId] = true; else delete load[tabId];
  st.load = load;
  save();
}

function navForget(tabId) {
  navStep.delete(tabId);
  if (st.hist && st.hist[tabId]) { st.hist = Object.assign({}, st.hist); delete st.hist[tabId]; }
  if (st.load && st.load[tabId]) { st.load = Object.assign({}, st.load); delete st.load[tabId]; }
}

// The step found nothing: nothing is behind (by -1) or ahead (by 1) after all.
function navNothing(tabId, by) {
  const h = (st.hist || {})[tabId];
  if (!h) return;
  const fixed = by < 0 ? {list: h.list.slice(h.at), at: 0} : {list: h.list.slice(0, h.at + 1), at: h.at};
  st.hist = Object.assign({}, st.hist, {[tabId]: fixed});
  save();
}

// The window the person sees in a site's tab: its second window while it is open, else its own.
function navTab(site) {
  const entry = st.tabs.find((t) => t.site === site);
  if (!entry) return null;
  const id = st.second && st.second.site === site ? st.second.tab : entry.tab;
  return id === null || id === undefined ? null : id;
}

function navigate(site, act) {
  const id = navTab(site);
  if (id === null) return;
  activate(site);
  const h = (st.hist || {})[id];
  const here = h ? h.list[h.at] || '' : '';
  if (act === 'back' || act === 'forward') {
    const by = act === 'back' ? -1 : 1;
    if (by < 0 && here.startsWith(blockedPage())) {     // our page: its own Back, the website shown before
      if (pageOf(id)) backBlocked(id);
      return;
    }
    if (!h || h.list[h.at + by] === undefined) return;   // greyed out: nowhere to go
    navStep.set(id, {by, at: Date.now()});
    const done = () => { if (chrome.runtime.lastError) { navStep.delete(id); navNothing(id, by); } };
    if (by < 0) chrome.tabs.goBack(id, done); else chrome.tabs.goForward(id, done);
  } else if (act === 'reload') {
    chrome.tabs.reload(id, {bypassCache: false}, () => void chrome.runtime.lastError);
  } else if (act === 'stop') {
    chrome.tabs.sendMessage(id, {cmd: 'stop'}, {frameId: 0}, () => void chrome.runtime.lastError);
  }
}

chrome.webNavigation.onCommitted.addListener((e) => ready.then(() => navNote(e, false)));
chrome.webNavigation.onHistoryStateUpdated.addListener((e) => ready.then(() => navNote(e, true)));
chrome.webNavigation.onReferenceFragmentUpdated.addListener((e) => ready.then(() => navNote(e, true)));
chrome.tabs.onUpdated.addListener((tabId, change) => ready.then(() => {
  if (change.status === 'loading' || change.status === 'complete') navLoading(tabId, change.status === 'loading');
}));
// The tabs popup (28 December 2026): its own file, in this worker (the tests run this file without it).
if (typeof importScripts === 'function') importScripts('tabswitch.js');

// P198 fault reports (owner, 28 December 2026: "build a feature for tc and wc to send logs automatically when something
// unusual happens"; docs/guides/fault-logs.md and the thin-clients guide, "Fault reports to the ERP, the thin client's
// part"). As the Windows client does for its Browser, every 5 seconds this asks the website in front whether it answers:
// the top frame of the active tab of the window last in front. alive.js answers in every frame, with whether the page
// is out of sight (the Web window hidden behind the Desk). Not answered for 15 seconds while in sight and with no
// "Leave site?" box or print window open in its tab (box.js, the browser's own events only: nothing goes into a
// website's world; an alert, confirm or prompt is not seen, and a page behind one counts as hung): "hung"; answered
// again: "back"; a page that answered and then is gone, or refuses, twice
// in a row, without a new page in its tab: "crashed". The word alone goes to the helper (thinclient-web-bt-host, into
// faults.json for thinclient-faults), part "browser" there: never an address or a title. A file window does not stop
// the page, so nothing is needed for it. Every listener is added only where the browser has it.
const WF_EVERY = 5000, WF_HUNG = 15000, WF_MINUTE = 60000;
const wfDocs = new Map();       // documentId -> what is known of it
const wfBoxes = new Map();      // a frame's line -> its tab, while a box or a print window is open in it
let wfTicked = -Infinity;
function wfTell(what) {
  try {
    chrome.runtime.sendNativeMessage('in.unformat.thinclient_webbt', {type: 'fault', what}, () => void chrome.runtime.lastError);
  } catch (e) { /* no helper: nothing */ }
}
function wfMoved(tabId, frameId) {
  if (frameId !== 0) return;
  for (const doc of wfDocs.values()) if (doc.tabId === tabId) doc.moved = true;
}
function wfMissed(doc) {
  if (!doc.answered || doc.moved || doc.crashed) return;
  doc.misses += 1;
  if (doc.misses >= 2) {
    doc.crashed = true;
    wfTell('crashed');
  }
}
if (chrome.runtime.onConnect) {
  chrome.runtime.onConnect.addListener((line) => {
    if (!line.sender || line.sender.id !== chrome.runtime.id || !line.sender.tab) return;
    if (line.name !== 'thinclient-box' && line.name !== 'thinclient-print') return;
    line.onMessage.addListener((msg) => {
      if (msg && msg.open === true) wfBoxes.set(line, line.sender.tab.id);
      else if (msg && msg.open === false) wfBoxes.delete(line);
    });
    line.onDisconnect.addListener(() => { wfBoxes.delete(line); });
  });
}
if (chrome.webNavigation.onBeforeNavigate) chrome.webNavigation.onBeforeNavigate.addListener((d) => wfMoved(d.tabId, d.frameId));
chrome.webNavigation.onCommitted.addListener((d) => wfMoved(d.tabId, d.frameId));
if (chrome.tabs.onRemoved) {
  chrome.tabs.onRemoved.addListener((tabId) => { for (const [id, doc] of wfDocs) if (doc.tabId === tabId) wfDocs.delete(id); });
}
async function wfRound() {
  const now = performance.now();
  if (now - wfTicked < WF_EVERY - 1000) return;
  const stood = now - wfTicked > 3 * WF_EVERY;   // the PC slept, or this worker stood still
  wfTicked = now;
  let tab = null;
  try {
    const win = await chrome.windows.getLastFocused({populate: true});
    if (win && win.state !== 'minimized') tab = (win.tabs || []).find((t) => t.active) || null;
  } catch (e) { tab = null; }
  let frame = null;
  if (tab) {
    try {
      frame = ((await chrome.webNavigation.getAllFrames({tabId: tab.id})) || []).find((f) => f.frameId === 0) || null;
    } catch (e) { frame = null; }
  }
  if (frame && !/^https?:/.test(frame.url || '')) frame = null;   // our own pages (the + tab, the refused page) only answer for themselves
  for (const [id, doc] of wfDocs) {
    if (frame && frame.documentId === id) continue;
    if (!tab || doc.tabId !== tab.id || doc.moved || !doc.answered || doc.crashed) { wfDocs.delete(id); continue; }
    wfMissed(doc);
  }
  if (!frame || !frame.documentId) return;
  const boxed = new Set(wfBoxes.values());
  const id = frame.documentId;
  let doc = wfDocs.get(id);
  if (!doc) {
    doc = {tabId: tab.id, waits: false, from: now, asked: -Infinity, told: false, answered: false, misses: 0,
           hidden: false, moved: false, crashed: false};
    wfDocs.set(id, doc);
  }
  if (doc.crashed) return;
  if (!doc.waits || stood || boxed.has(doc.tabId)) doc.from = now;
  if (doc.waits && !doc.told && !doc.hidden && now - doc.from >= WF_HUNG) {
    doc.told = true;
    wfTell('hung');
  }
  if (doc.told && now - doc.asked < WF_MINUTE) return;   // it hangs: its questions would only pile up
  doc.waits = true;
  doc.asked = now;
  chrome.tabs.sendMessage(doc.tabId, {type: 'tc-alive'}, {documentId: id}).then((a) => {
    if (wfDocs.get(id) !== doc) return;
    doc.waits = false;
    doc.answered = true;
    doc.misses = 0;
    doc.hidden = !!(a && a.hidden);
    if (doc.told) {
      doc.told = false;
      wfTell('back');
    }
  }, () => {
    if (wfDocs.get(id) !== doc) return;
    doc.waits = false;   // a no is an answer too: that page has gone
    wfMissed(doc);
  });
}
setInterval(() => { wfRound().catch(() => {}); }, WF_EVERY);
