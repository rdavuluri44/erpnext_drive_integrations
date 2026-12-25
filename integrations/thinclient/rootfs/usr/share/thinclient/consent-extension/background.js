// The consent extension's link to the support gate (P194). Only this extension can reach the helper (native
// messaging, allowed for this extension's identity only); web pages cannot. Messages from the gate go to the page
// the person sees; their answer comes back only from a real click in the prompt (content.js checks isTrusted).
let port = null;
let last = null;   // the latest request or banner, so a page opened meanwhile shows it too
const tokenWaiters = [];   // P219: Desk pages waiting for the Web app's token
const infoWaiters = [];    // 20 December 2026: Desk pages waiting for tc_desk and tc_version (their user menu)
// P258: the update notice ("An update is ready. Restart to finish it."): its state from thinclient-profile-ctl, asked
// every 30 seconds through the helper and sent to every page (update-notice.js draws it); "Restart now" waits for its
// answer here.
let update = null;
const restartWaiters = [];
// P281: a page's asks about the PC's shared Bluetooth (bluetooth.js), answered by the helper in order.
const btWaiters = [];
// 22 December 2026 (owner: "give speaker icon to left of time / with dropdown volume ctrl with zero as mute"): the Desk
// page's asks about the sound level (content.js passes them on), answered by the helper in order.
const volumeWaiters = [];
// P198 (agreed with the Desk's team, 25 December 2026): Lock and Switch off in the person's menu, for the Desk's own page
// only (its origin, as the token); the helper answers {type: 'lock' | 'switch-off', ok, error?} in order.
const lockWaiters = [];
const switchWaiters = [];
const MENU_ERRORS = ['not-signed-in', 'other-desk-signed-in', 'busy', 'kept-on', 'failed'];
function menuAnswer(msg) {
  if (msg.ok === true) return {ok: true};
  return {ok: false, error: MENU_ERRORS.includes(msg.error) ? msg.error : 'failed'};
}
// P310: the agreed text of a frame's ask about the Bluetooth, in the page's top frame (bluetooth.js draws it there).
function showInTop(tabId, ask, answer) {
  const state = ask === 'done' || !answer || typeof answer.state !== 'string' ? '' : answer.state;
  chrome.tabs.sendMessage(tabId, {type: 'bluetooth-show', state}, {frameId: 0}, () => void chrome.runtime.lastError);
}
function askUpdate() { if (port) port.postMessage({type: 'update-status'}); }
function tellTabs(msg) {
  chrome.tabs.query({}, (tabs) => tabs.forEach((t) => chrome.tabs.sendMessage(t.id, msg, () => void chrome.runtime.lastError)));
}

function connect() {
  port = chrome.runtime.connectNative('in.unformat.thinclient_consent');
  port.onMessage.addListener((msg) => {
    if (msg && msg.type === 'web-token') {   // P219: the answer to a Desk page's request, not for the screen
      const waiting = tokenWaiters.splice(0);
      waiting.forEach((reply) => reply(typeof msg.token === 'string' && msg.token ? {token: msg.token} : null));
      return;
    }
    if (msg && msg.type === 'tc-info') {   // the answer to a Desk page's "tc-info"
      const info = {tc_desk: typeof msg.tc_desk === 'string' ? msg.tc_desk : '',
                    tc_version: typeof msg.tc_version === 'string' ? msg.tc_version : ''};
      // P198: what this image's PC side can do (an older image sends none, and the page then shows neither item)
      if (Array.isArray(msg.can)) info.can = msg.can.filter((c) => typeof c === 'string' && /^[a-z0-9-]{1,32}$/.test(c)).slice(0, 16);
      infoWaiters.splice(0).forEach((reply) => reply(info));
      return;
    }
    if (msg && msg.type === 'update') {   // P258: the notice's state, for update-notice.js in every page
      const changed = JSON.stringify(msg) !== JSON.stringify(update);
      update = msg;
      if (changed) tellTabs(msg);
      return;
    }
    if (msg && msg.type === 'bluetooth') {   // P281: the desk's answer about the shared Bluetooth
      const reply = btWaiters.shift();
      if (reply) reply(msg);
      return;
    }
    if (msg && msg.type === 'volume') {   // 22 December 2026: the sound level, for the Desk bar's speaker
      const reply = volumeWaiters.shift();
      if (reply) reply({ok: msg.ok === true, available: msg.available === true, level: msg.level});
      return;
    }
    if (msg && (msg.type === 'lock' || msg.type === 'switch-off')) {   // P198: the person's menu
      const reply = (msg.type === 'lock' ? lockWaiters : switchWaiters).shift();
      if (reply) reply(menuAnswer(msg));
      return;
    }
    if (msg && msg.type === 'update-restart') {   // P258: the answer to "Restart now"
      const reply = restartWaiters.shift();
      if (reply) reply(msg);
      if (msg.ok) askUpdate();
      return;
    }
    last = (msg.type === 'ended' || msg.type === 'withdrawn') ? null : msg;
    chrome.tabs.query({}, (tabs) => tabs.forEach((t) => chrome.tabs.sendMessage(t.id, msg, () => void chrome.runtime.lastError)));
  });
  port.onDisconnect.addListener(() => {
    port = null;
    last = null;
    tokenWaiters.splice(0).forEach((reply) => reply(null));
    infoWaiters.splice(0).forEach((reply) => reply({retry: true}));   // the page asks again
    restartWaiters.splice(0).forEach((reply) => reply(null));
    btWaiters.splice(0).forEach((reply) => reply(null));
    volumeWaiters.splice(0).forEach((reply) => reply(null));
    lockWaiters.splice(0).forEach((reply) => reply({ok: false, error: 'failed'}));
    switchWaiters.splice(0).forEach((reply) => reply({ok: false, error: 'failed'}));
    setTimeout(connect, 5000);
  });
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!sender.tab || sender.id !== chrome.runtime.id) return;
  if (msg && msg.type === 'hello') { reply(last); return; }
  if (msg && msg.type === 'update-hello') { reply(update); askUpdate(); return; }   // P258
  if (msg && msg.type === 'update-later') { if (port) port.postMessage({type: 'update-later'}); return; }
  if (msg && msg.type === 'update-restart') {
    if (!port) { reply(null); return; }
    restartWaiters.push(reply);
    port.postMessage({type: 'update-restart', signout: msg.signout === true});
    return true;   // the answer comes later
  }
  if (msg && msg.type === 'bluetooth') {   // P281
    if (!port || (msg.ask !== 'want' && msg.ask !== 'done')) { reply(null); return; }
    // P310: an ask from a frame inside the page: the text is drawn in the page's top frame
    btWaiters.push(sender.frameId ? (answer) => { showInTop(sender.tab.id, msg.ask, answer); reply(answer); } : reply);
    port.postMessage({type: 'bluetooth', ask: msg.ask});
    return true;   // the answer comes later
  }
  if (msg && msg.type === 'web-token') {
    // P219: the Web app's token, for the Desk's own page only (its origin, as the browser reports it). The helper
    // reads it from the token file only the kiosk user can read.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    if (!port || !deskOrigin || origin !== deskOrigin) { reply(null); return; }
    tokenWaiters.push(reply);
    port.postMessage({type: 'web-token'});
    return true;   // the answer comes later
  }
  if (msg && msg.type === 'tc-info') {
    // 20 December 2026: the desk's number and the thin client's short number, for the Desk's own page only (the same
    // check as the token's). The helper reads them from the kernel line and the running slot.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      // Not answerable yet (no helper, or the Desk's address not known): the page asks again (content.js).
      if (!port || !deskOrigin) { reply({retry: true}); return; }
      if (origin !== deskOrigin) { reply(null); return; }
      infoWaiters.push(reply);
      port.postMessage({type: 'tc-info'});
    });
    return true;   // the answer comes later
  }
  if (msg && msg.type === 'volume') {
    // 22 December 2026: read ({type: 'volume'}) or set ({type: 'volume', level: 0 to 100}) the sound level, for the
    // Desk's own page only (the same check as the token's); thinclient-sound does it.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    const level = Number.isInteger(msg.level) && msg.level >= 0 && msg.level <= 100 ? msg.level : null;
    deskReady.then(() => {
      if (!port || !deskOrigin || origin !== deskOrigin || ('level' in msg && level === null)) { reply(null); return; }
      volumeWaiters.push(reply);
      port.postMessage(level === null ? {type: 'volume'} : {type: 'volume', level});
    });
    return true;   // the answer comes later
  }
  if (msg && (msg.type === 'lock' || msg.type === 'switch-off')) {
    // P198: Lock and Switch off in the person's menu, from the Desk's own page only (the same check as the token's).
    // Any other page gets nothing and the helper is not asked.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      if (!deskOrigin || origin !== deskOrigin) { reply(null); return; }
      if (!port) { reply({ok: false, error: 'failed'}); return; }
      (msg.type === 'lock' ? lockWaiters : switchWaiters).push(reply);
      port.postMessage({type: msg.type});
    });
    return true;   // the answer comes later
  }
  if (msg && msg.type === 'tc-name') {
    // The session lock: the Desk's full name and user, from the Desk's own page only (the same check as the token's).
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      if (port && deskOrigin && origin === deskOrigin && typeof msg.name === 'string' && typeof msg.user === 'string') {
        port.postMessage({type: 'tc-name', name: msg.name.slice(0, 140), user: msg.user.slice(0, 254)});
      }
    });
    return;
  }
  if (port && msg && (msg.type === 'answer' || msg.type === 'end')) port.postMessage(msg);
});

connect();
askUpdate();
setInterval(askUpdate, 30000);   // P258

// A page the thin client may not open (owner, 7 December 2026): the website a sign-out ends on, or an outside link.
// Instead of "This page is blocked", the tab goes back to the Desk, which shows the sign-in page when nobody is signed
// in. desk.json comes from the signed settings (thinclient-settings). At most three times a minute per tab, so a Desk
// that itself leads to a refused page never makes a loop (the refused page then stays).
let desk = '';
let deskOrigin = '';   // P219: the only page that gets the Web app's token
const deskReady = fetch(chrome.runtime.getURL('desk.json')).then((r) => r.json()).then((d) => {
  desk = (d && d.desk) || '';
  try { deskOrigin = desk ? new URL(desk).origin : ''; } catch (e) { deskOrigin = ''; }
}).catch(() => {});
const backs = new Map();
chrome.webNavigation.onErrorOccurred.addListener((e) => {
  if (e.frameId !== 0 || !desk || e.error !== 'net::ERR_BLOCKED_BY_ADMINISTRATOR') return;
  const now = Date.now();
  const recent = (backs.get(e.tabId) || []).filter((t) => now - t < 60000);
  if (recent.length >= 3) return;
  recent.push(now);
  backs.set(e.tabId, recent);
  chrome.tabs.update(e.tabId, {url: desk});
});

// P252 (owner, 14 December 2026): a sign-in left waiting longer than the sign-in gateway's cookie lives (5 minutes)
// comes back to the gateway's return address with an empty 400, and Chromium shows "HTTP ERROR 400". The tab goes back
// to the Desk instead, which starts the sign-in again; the sign-in service still has the passkey just used, so the
// person lands in the Desk without a second prompt. Only a top-level load of that address that ended in 400, at most
// three times a minute per tab (as above), so a sign-in that keeps failing stays on its page. The ERP's own restart
// page (P252, register AUTHENTIK-20) does the same on any browser; this covers an ERP that does not carry it yet.
const CALLBACK_PATH = '/outpost.goauthentik.io/callback';
const restarts = new Map();
chrome.webRequest.onCompleted.addListener((d) => {
  if (d.frameId !== 0 || d.type !== 'main_frame' || d.statusCode !== 400 || d.tabId < 0) return;
  let u;
  try { u = new URL(d.url); } catch (e) { return; }
  if (u.protocol !== 'https:' || u.pathname !== CALLBACK_PATH) return;
  deskReady.then(() => {
    if (!desk) return;
    const now = Date.now();
    const recent = (restarts.get(d.tabId) || []).filter((t) => now - t < 60000);
    if (recent.length >= 3) return;
    recent.push(now);
    restarts.set(d.tabId, recent);
    chrome.tabs.update(d.tabId, {url: desk}, () => void chrome.runtime.lastError);
  });
}, {urls: ['https://*/outpost.goauthentik.io/callback*'], types: ['main_frame']});

// No second ordinary browser window (P194; owner, 11 December 2026: "block it"). On Chromium 156 Ctrl+N opens a
// "normal" window whose tab no page opened (no openerTabId); the Desk's own windows are "popup" windows opened by its
// page (window.open with a size: print view, sign-in), and a link or window.open without a size opens a tab in the same
// window. So a new normal window none of whose tabs a page opened is closed, unless it is the only normal window (the
// kiosk's own, at start). Its tabs may not be listed yet when the event comes: then it is looked at once more.
function closeKeyboardWindow(id, tries) {
  chrome.windows.getAll({populate: true}, (all) => {
    if (chrome.runtime.lastError || !all) return;
    const win = all.find((w) => w.id === id);
    // P231: with the Web app the Desk is an "app" window, so the kiosk's own window is the only window at start, of
    // whichever type; a normal window beside any other window is never the kiosk's own.
    if (!win || win.type !== 'normal' || all.length < 2) return;
    const tabs = win.tabs || [];
    if (!tabs.length) {
      if (tries > 0) setTimeout(() => closeKeyboardWindow(id, tries - 1), 300);
      return;
    }
    if (tabs.some((t) => deskTarget(t.pendingUrl || t.url))) return;   // P276: goes to the Desk (below)
    if (tabs.some((t) => t.openerTabId !== undefined)) return;
    chrome.windows.remove(id, () => void chrome.runtime.lastError);
  });
}
chrome.windows.onCreated.addListener((w) => { if (w.type === 'normal') closeKeyboardWindow(w.id, 3); });

// P276 (owner, 16 December 2026): links to our own ERP open in the Desk. Chromium opens a page's link to a new window
// from the Desk's app window in an ordinary browser window (tabs and an address bar); one that shows the Desk or a
// page of the business system (an application's "open in new tab", a pasted address, an address the Web app handed
// over) is loaded in the Desk's own window instead, through the Desk's deep links, and its window closes. Pop-up
// windows (print view, sign-in) and other addresses keep their own window. Each move is logged (the host only).
function deskTarget(url) {
  if (!desk || !deskOrigin || !url) return '';
  let u;
  let d;
  try { u = new URL(url); d = new URL(desk); } catch (e) { return ''; }
  if (u.origin !== deskOrigin) return '';
  const withMarker = (base, search) => {
    const q = new URLSearchParams(search);
    q.set('thinclient', '1');   // a new query: the Desk loads again (a new fragment alone would not)
    return base + '?' + q.toString();
  };
  if (u.pathname === d.pathname || u.pathname === '/' || u.pathname === '/place_holder') {
    return withMarker(u.origin + u.pathname, u.search) + u.hash;
  }
  if (/^\/(desk\/|insights(?=[\/?]|$))[^\s\\]*$/.test(u.pathname + u.search)) {
    return withMarker(d.origin + d.pathname, '') + '#open:' + u.pathname + u.search;
  }
  return '';
}

function linkLog(event) {
  if (port) port.postMessage({type: 'log', event, host: deskOrigin.replace(/^https:\/\//, '')});
}

const moving = new Set();
function toDesk(tab, url) {
  const target = deskTarget(url);
  if (!target || moving.has(tab.id)) return;
  chrome.windows.getAll({populate: true}, (all) => {
    if (chrome.runtime.lastError || !all) return;
    // The Desk's own window: the kiosk's first (its lowest id), which shows the Desk.
    const deskWin = all.filter((w) => (w.tabs || []).some((t) => (t.url || '').startsWith(deskOrigin)))
      .sort((a, b) => a.id - b.id)[0];
    const win = all.find((w) => w.id === tab.windowId);
    if (!deskWin || !win || deskWin.id === win.id || win.type !== 'normal') return;
    const deskTab = deskWin.tabs.find((t) => (t.url || '').startsWith(deskOrigin)) || deskWin.tabs[0];
    moving.add(tab.id);
    chrome.tabs.update(deskTab.id, {url: target}, () => {
      void chrome.runtime.lastError;
      if ((win.tabs || []).length <= 1) chrome.windows.remove(win.id, () => void chrome.runtime.lastError);
      else chrome.tabs.remove(tab.id, () => void chrome.runtime.lastError);
      setTimeout(() => moving.delete(tab.id), 10000);
      linkLog('desk-link-moved-into-the-desk');
    });
  });
}
chrome.tabs.onCreated.addListener((tab) => deskReady.then(() => toDesk(tab, tab.pendingUrl || tab.url)));
chrome.tabs.onUpdated.addListener((tabId, change, tab) => {
  if (change.url) deskReady.then(() => toDesk(tab, change.url));
});
