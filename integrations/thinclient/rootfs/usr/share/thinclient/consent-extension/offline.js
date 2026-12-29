// The last copy without a connection (P198, 29 December 2026): the thin client's side of the Windows client's
// "keepOffline" (integrations/desktop-client/CONTRACT.md section 5, docs/guides/desktop-client.md "The last copy"), the
// same texts, limits and clearing (owner, 29 December 2026: "whatever is done at one place, also changes in the
// other"). Loaded by background.js (importScripts), so it shares its desk, deskOrigin, deskReady and port.
//
// - What is kept: the lines the Desk sends ({source: 'desk', type: 'keep-offline', inbox, tasks} on its own page,
//   desk-offline.js hands them here with the page's signed-in user): the person's own Inbox decisions and own tasks as
//   last read, without pay or amounts (the server chooses them, team_tasks/offline_copy.py). At most 50 of each, of
//   {title, detail} strings of up to 200 characters; anything else drops the whole message. Two empty lists clear it.
// - Where: in this worker's memory and in chrome.storage.session, which Chromium holds in memory only and never
//   writes to disk; never chrome.storage.local or any file. The worker stays running while the helper's native port
//   is open (Chromium 105 and later); if it ends anyway, the copy comes back from the session storage, and a browser
//   restart ends both.
// - How long: offline_hours (desk.json, 0 to 12, default 12; 0 keeps nothing), counted on the PC's clock since it
//   started, sleep included (CLOCK_BOOTTIME, from the helper: "uptime"), which nobody can set. Without that clock's
//   answer nothing is kept and a copy is not shown: it is cleared.
// - Cleared: after offline_hours; when the Desk's tab leaves the Desk's address or goes to its /login (a sign-out, a
//   session the server ended); when the Desk's page says another person, or nobody (Guest), is signed in; when a
//   helper starts seeing the screen (Get help's "active"); and with the browser (a restart, a kiosk start, a session
//   that ended, Personal, a lock that another person met: each of those starts the kiosk again).
// - When it shows: once the Desk has been open, 5 seconds after the Desk's address stopped answering. Its address is
//   tested (a HEAD of /api/method/ping without cookies, as the start page tests it) every 15 s while a tab shows the
//   Desk, and every 2 s from a failed test, a failed load of the Desk or the page's own "offline" event until it
//   answers again. The cover lies over the Desk's page (desk-offline.js), so the Desk and unsaved work stay under it; a
//   Desk tab whose own load failed shows our page (offline.html) and goes back to the Desk when it answers.
// Written with AI assistance (Claude).
'use strict';
const tcOffline = (() => {
  const MOST_LINES = 50, MOST_TEXT = 200, MOST_HOURS = 12, HOUR_MS = 3600000;
  const AFTER_MS = 5000;        // the Windows client's: "No connection" 5 seconds after the connection went
  const TEST_MS = 2000;         // tests while it does not answer
  const STEADY_MS = 15000;      // tests while it answers and a tab shows the Desk
  const PROBE_MS = 4000;        // one test's longest wait
  const CHECK_MS = 60000;       // how often the copy's age is looked at
  const UPTIME_MS = 3000;       // the helper's clock's longest wait
  const KEY = 'tc-offline-copy';
  const PROBE_PATH = '/api/method/ping';
  // A load that failed for want of a connection; other errors (a refused page, a certificate) are not ours.
  const NET_ERRORS = new Set(['net::ERR_INTERNET_DISCONNECTED', 'net::ERR_NAME_NOT_RESOLVED',
    'net::ERR_NAME_RESOLUTION_FAILED', 'net::ERR_ADDRESS_UNREACHABLE', 'net::ERR_CONNECTION_TIMED_OUT',
    'net::ERR_CONNECTION_REFUSED', 'net::ERR_CONNECTION_RESET', 'net::ERR_CONNECTION_CLOSED',
    'net::ERR_CONNECTION_FAILED', 'net::ERR_NETWORK_CHANGED', 'net::ERR_TIMED_OUT',
    'net::ERR_PROXY_CONNECTION_FAILED', 'net::ERR_EMPTY_RESPONSE']);
  const PAGE = chrome.runtime.getURL('offline.html');
  const session = chrome.storage && chrome.storage.session;
  const clock = () => (typeof performance === 'object' && performance ? performance.now() : Date.now());

  let hours = MOST_HOURS;
  const settled = fetch(chrome.runtime.getURL('desk.json')).then((r) => r.json()).then((d) => {
    const h = d && d.offline_hours;
    if (h !== undefined) hours = Number.isInteger(h) && h >= 0 && h <= MOST_HOURS ? h : 0;   // nonsense keeps nothing
  }).catch(() => {});

  // ---- the copy ----
  let copy = null;     // {inbox, tasks, user, at}; at: milliseconds since the PC started, sleep included
  function lines(list) {
    if (!Array.isArray(list) || list.length > MOST_LINES) return null;
    const out = [];
    for (const v of list) {
      if (!v || typeof v !== 'object' || typeof v.title !== 'string' || v.title.length > MOST_TEXT) return null;
      if (v.detail !== undefined && (typeof v.detail !== 'string' || v.detail.length > MOST_TEXT)) return null;
      out.push({title: v.title, detail: v.detail || ''});
    }
    return out;
  }
  // The page's signed-in user; '' for nobody (Guest).
  const userOf = (u) => (typeof u === 'string' && u.trim() && u.length <= 254 && u.trim() !== 'Guest' ? u.trim() : '');
  const items = () => (copy ? {inbox: copy.inbox, tasks: copy.tasks} : {inbox: [], tasks: []});
  function save() {
    if (!session) return;
    try { (copy ? session.set({[KEY]: copy}) : session.remove(KEY)).catch(() => {}); } catch (e) { /* in memory only */ }
  }
  const restored = !session ? Promise.resolve() : Promise.resolve().then(() => session.get(KEY)).then((got) => {
    const c = got && got[KEY];
    if (copy || !c || typeof c !== 'object') return;
    const inbox = lines(c.inbox), tasks = lines(c.tasks), user = userOf(c.user);
    if (inbox && tasks && user && Number.isSafeInteger(c.at)) copy = {inbox, tasks, user, at: c.at};
  }).catch(() => {});
  function clear(why) {
    if (!copy) return;
    copy = null;
    save();
    if (why) log('offline-copy-cleared-' + why);
    tell();
  }

  // The PC's clock since it started, sleep included (the helper's CLOCK_BOOTTIME), or null without an answer.
  const uptimeWaiters = [];
  function uptime() {
    return new Promise((resolve) => {
      if (!port) { resolve(null); return; }
      let done = false;
      const finish = (ms) => { if (!done) { done = true; resolve(ms); } };
      uptimeWaiters.push(finish);
      setTimeout(() => {
        const i = uptimeWaiters.indexOf(finish);
        if (i >= 0) uptimeWaiters.splice(i, 1);
        finish(null);
      }, UPTIME_MS);
      port.postMessage({type: 'uptime'});
    });
  }
  async function keep(inbox, tasks, user) {
    await Promise.all([settled, restored]);
    if ((!inbox.length && !tasks.length) || !hours || !user) { clear(user ? '' : 'nobody'); return; }
    const at = await uptime();
    if (at === null) { clear('no-clock'); return; }
    copy = {inbox, tasks, user, at};
    save();
    tell();
  }
  // Too old, or the clock went back (a restart the worker outlived: not possible, so it is cleared), or no clock.
  async function check() {
    await Promise.all([settled, restored]);
    if (!copy) return;
    const now = await uptime();
    if (copy && (now === null || now < copy.at || now - copy.at >= hours * HOUR_MS)) clear(now === null ? 'no-clock' : 'old');
  }

  // ---- the connection ----
  let deskEver = false;       // a tab showed the Desk since this browser started
  let lostAt = null;          // clock() of the first failed test; null while the Desk answers
  let shown = false;          // the cover is up
  let fast = 0, late = 0, testing = null;
  const deskTabs = new Set();   // tabs whose top frame shows the Desk
  const parked = new Set();     // Desk tabs on our page after a failed load
  const atDesk = (url) => {
    if (!deskOrigin || typeof url !== 'string') return false;
    let u;
    try { u = new URL(url); } catch (e) { return false; }
    return u.origin === deskOrigin && u.pathname !== '/login' && !u.pathname.startsWith('/login/');
  };
  async function reachable() {
    const stop = typeof AbortController === 'function' ? new AbortController() : null;
    const timer = setTimeout(() => { if (stop) stop.abort(); }, PROBE_MS);
    try {
      await fetch(deskOrigin + PROBE_PATH, {method: 'HEAD', mode: 'no-cors', cache: 'no-store', credentials: 'omit',
                                            signal: stop ? stop.signal : undefined});
      return true;
    } catch (e) {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }
  function test() {
    if (testing) return testing;
    testing = (async () => {
      await deskReady;
      if (!deskOrigin) return;
      const up = await reachable();
      if (up) {
        lostAt = null;
        if (fast) { clearInterval(fast); fast = 0; }
        clearTimeout(late);
      } else {
        if (lostAt === null) {
          lostAt = clock();
          late = setTimeout(() => void update(), AFTER_MS + 50);
        }
        if (!fast) fast = setInterval(() => void test(), TEST_MS);
      }
      await update();
    })().finally(() => { testing = null; });
    return testing;
  }
  async function update() {
    const lost = deskEver && lostAt !== null && clock() - lostAt >= AFTER_MS;
    if (lost || parked.size) await check();
    if (lost !== shown) { shown = lost; tell(); }
    if (lostAt === null) back();
  }
  // Parked tabs go back to the Desk once it answers.
  function back() {
    for (const tab of [...parked]) {
      parked.delete(tab);
      if (desk) chrome.tabs.update(tab, {url: desk}, () => void chrome.runtime.lastError);
    }
  }
  // To the Desk's page (desk-offline.js draws or removes the cover) and to our own page.
  function tell() {
    deskReady.then(() => {
      if (!deskOrigin) return;
      const msg = {type: 'offline-cover', origin: deskOrigin, on: shown, items: items()};
      for (const tab of deskTabs) chrome.tabs.sendMessage(tab, msg, {frameId: 0}, () => void chrome.runtime.lastError);
      if (parked.size) chrome.runtime.sendMessage({type: 'offline-page', items: items()}, () => void chrome.runtime.lastError);
    });
  }
  function log(event) {
    if (port && /^[a-z-]{1,60}$/.test(event)) port.postMessage({type: 'log', event, host: ''});
  }

  // ---- what happens in the tabs ----
  chrome.webNavigation.onCommitted.addListener((e) => {
    if (e.frameId !== 0) return;
    deskReady.then(() => {
      const url = e.url || '';
      if (url.startsWith(PAGE) || url.startsWith('chrome-error:')) return;
      parked.delete(e.tabId);
      if (atDesk(url)) {
        // The Desk's own tab only: one no page opened (a print view or a window of the Desk's own has an opener).
        chrome.tabs.get(e.tabId, (tab) => {
          if (chrome.runtime.lastError || !tab || tab.openerTabId !== undefined) return;
          deskTabs.add(e.tabId);
          deskEver = true;
        });
        return;
      }
      if (deskTabs.delete(e.tabId)) clear('left');   // the sign-out, or a session the server ended
    });
  });
  chrome.webNavigation.onErrorOccurred.addListener((e) => {
    if (e.frameId !== 0 || !NET_ERRORS.has(e.error)) return;
    deskReady.then(() => {
      if (!deskTabs.has(e.tabId) || !(e.url || '').startsWith(deskOrigin + '/')) return;
      parked.add(e.tabId);
      chrome.tabs.update(e.tabId, {url: PAGE}, () => void chrome.runtime.lastError);
      void test();
    });
  });
  chrome.tabs.onRemoved.addListener((tab) => { deskTabs.delete(tab); parked.delete(tab); });

  // The Desk's page (desk-offline.js) and our own page.
  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (!msg || typeof msg.type !== 'string' || !msg.type.startsWith('offline-') || sender.id !== chrome.runtime.id || !sender.tab) return;
    if (msg.type === 'offline-page-hello') {
      if ((sender.url || '').startsWith(PAGE)) { reply({items: items()}); }
      return;
    }
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    const fromDesk = () => !!deskOrigin && origin === deskOrigin && sender.frameId === 0;
    if (msg.type === 'offline-hello') {
      deskReady.then(() => reply(fromDesk() ? {on: shown, items: items()} : null));
      return true;   // the answer comes later
    }
    deskReady.then(() => {
      if (!fromDesk()) return;
      if (msg.type === 'offline-keep') {
        const inbox = lines(msg.inbox), tasks = lines(msg.tasks);
        if (inbox && tasks) void keep(inbox, tasks, userOf(msg.user));
      } else if (msg.type === 'offline-user') {
        restored.then(() => { if (copy && copy.user !== userOf(msg.user)) clear('other-person'); });
      } else if (msg.type === 'offline-hint') {
        void test();
      }
    });
  });

  setInterval(() => void check(), CHECK_MS);
  setInterval(() => {
    if (!deskEver || fast) return;
    chrome.tabs.query({}, (tabs) => {
      if ((tabs || []).some((t) => atDesk(t.url) || (t.url || '').startsWith(PAGE))) void test();
    });
  }, STEADY_MS);

  return Object.freeze({
    // A message of the helper, before background.js handles it: true when it was ours alone.
    fromHost(msg) {
      if (msg.type === 'uptime') {
        const w = uptimeWaiters.shift();
        if (w) w(Number.isSafeInteger(msg.ms) && msg.ms >= 0 ? msg.ms : null);
        return true;
      }
      if (msg.type === 'active') clear('support');   // a helper sees the screen from now on
      return false;
    },
  });
})();
