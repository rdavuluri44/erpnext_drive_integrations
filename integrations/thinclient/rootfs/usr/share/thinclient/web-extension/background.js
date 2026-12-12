// The Web app's own extension (P219; owner, 10 December 2026). The Web browser shows one window (--app: no address bar,
// no tabs). A site may open one second window, for a payment or sign-in page, only when its address is on the allowed
// list (sites.json, from the signed settings); it shows in the Web workspace and closing it goes back to the first.
// Never a tab. Anything else that opens (Ctrl+N, Ctrl+T, a window to a site not on the list, a third window) is closed:
// a new tab or window that no page opened is closed at once, whichever window is in front (the site's second window
// included; owner, 11 December 2026).
// An address the Web app is asked to open from outside (the Desk's site tile) loads in the first window. The browser's
// policy is the wall for where a page may go; this extension decides only which windows stay. Written with AI
// assistance (Claude).
let cfg = {hosts: [], tiles: ''};
fetch(chrome.runtime.getURL('sites.json')).then((r) => r.json()).then((d) => { cfg = Object.assign(cfg, d || {}); })
  .catch(() => {});

function allowed(url) {
  try {
    const u = new URL(url);
    if (u.protocol === 'file:') return !!cfg.tiles && url.startsWith(cfg.tiles.replace(/[^/]*$/, ''));
    if (u.protocol !== 'https:') return false;
    const h = u.hostname.toLowerCase();
    return cfg.hosts.some((d) => h === d || h.endsWith('.' + d));
  } catch (e) {
    return false;
  }
}

let main = null;      // {win, tab}: the Web window
let second = null;    // {win, tab}: the one second window a site may open
const waiting = new Set();   // new tabs whose address is not known yet

// The service worker may be stopped and started again at any time: which window is which is kept in session storage
// (in memory, gone with the browser). The worker is woken by the very event it must judge (a Ctrl+N after a quiet
// minute), so every event waits until the state is back; otherwise the new window would be taken for the first one
// (seen on the virtual PC, 11 December 2026).
function remember() { chrome.storage.session.set({main, second}); }
const ready = new Promise((resolve) => {
  chrome.storage.session.get(['main', 'second'], (got) => {
    main = main || (got && got.main) || null;
    second = second || (got && got.second) || null;
    if (main) { resolve(); return; }
    chrome.tabs.query({}, (tabs) => {
      if (tabs && tabs.length && !main) { main = {win: tabs[0].windowId, tab: tabs[0].id}; remember(); }
      resolve();
    });
  });
});

function close(tab) {
  waiting.delete(tab.id);
  chrome.tabs.remove(tab.id, () => void chrome.runtime.lastError);
}

function decide(tab, url) {
  if (!main) { main = {win: tab.windowId, tab: tab.id}; remember(); return; }
  if (tab.id === main.tab || (second && tab.id === second.tab)) return;
  // No page opened it and it has no address of its own (Ctrl+N, Ctrl+Shift+N, Ctrl+T, from any window): closed now.
  if (tab.openerTabId === undefined && (!url || url === 'about:blank' || !allowed(url))) { close(tab); return; }
  if (!url || url === 'about:blank') { waiting.add(tab.id); return; }   // its address comes with the next update
  waiting.delete(tab.id);
  if (!allowed(url)) { close(tab); return; }
  if (tab.openerTabId === undefined) {
    // From outside (the Desk asked for a site): the first window goes there.
    chrome.tabs.update(main.tab, {url}, () => void chrome.runtime.lastError);
    chrome.windows.update(main.win, {focused: true}, () => void chrome.runtime.lastError);
    close(tab);
    return;
  }
  if (second) { close(tab); return; }   // one second window at most
  chrome.windows.get(tab.windowId, {populate: true}, (w) => {
    if (chrome.runtime.lastError || !w) return;
    if (w.id !== main.win && w.tabs.length === 1) {
      second = {win: w.id, tab: tab.id};
      remember();
      return;
    }
    // A tab inside an existing window: it moves into a window of its own (never a tab).
    chrome.windows.create({tabId: tab.id, type: 'popup', focused: true}, (nw) => {
      if (chrome.runtime.lastError || !nw) { close(tab); return; }
      second = {win: nw.id, tab: tab.id};
      remember();
    });
  });
}

chrome.tabs.onCreated.addListener((tab) => ready.then(() => decide(tab, tab.pendingUrl || tab.url)));
chrome.tabs.onUpdated.addListener((tabId, change, tab) => ready.then(() => {
  if (waiting.has(tabId) && change.url) decide(tab, change.url);
  // The second window may only stay on the allowed sites.
  if (second && tabId === second.tab && change.url && change.url !== 'about:blank' && !allowed(change.url)) close(tab);
}));
chrome.windows.onRemoved.addListener((id) => ready.then(() => {
  if (second && id === second.win) {
    second = null;
    if (main) chrome.windows.update(main.win, {focused: true}, () => void chrome.runtime.lastError);
  } else if (main && id === main.win) {
    main = second;   // the second window, if any, becomes the Web window
    second = null;
  }
  remember();
}));

// A page the Web app may not open (blocked by its policy): the first window goes back, or to the tiles page; any
// other window closes. At most three times a minute, so a site that keeps leading to a refused page never loops.
const backs = new Map();
chrome.webNavigation.onErrorOccurred.addListener((e) => ready.then(() => {
  if (e.frameId !== 0 || e.error !== 'net::ERR_BLOCKED_BY_ADMINISTRATOR') return;
  // Only the first window goes back; any other tab on a refused page closes.
  if (!main || e.tabId !== main.tab) { close({id: e.tabId}); return; }
  const now = Date.now();
  const recent = (backs.get(e.tabId) || []).filter((t) => now - t < 60000);
  if (recent.length >= 3) return;
  recent.push(now);
  backs.set(e.tabId, recent);
  chrome.tabs.goBack(e.tabId, () => {
    if (chrome.runtime.lastError && cfg.tiles) chrome.tabs.update(e.tabId, {url: cfg.tiles});
  });
}));
