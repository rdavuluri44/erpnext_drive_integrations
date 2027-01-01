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
//   answers again. A test counts as answered when the background's request or the Desk page's own one (desk-offline.js,
//   from the page's address, which Local Network Access never blocks) gets any answer. The cover lies over the Desk's
//   page (desk-offline.js), so the Desk and unsaved work stay under it; a Desk tab whose own load failed shows our page
//   (offline.html, with Get help's question and strip as on every page) and goes back when the Desk answers, at least
//   2 s after it failed: when the load was the sign-out, the Desk's sign-in page or the sign-in service (desk.json's
//   signin_hosts), to that same address, the copy cleared first (a sign-out that never reached the server must not
//   sign the same person back in); from any other address the copy is cleared too and the tab goes to the Desk; a page
//   of the Desk goes back to the Desk. Where each parked tab goes is kept in chrome.storage.session as well, and a
//   parked tab that a new worker finds without it goes to the sign-out.
// - Never over Get help: no cover while its question or a helper's view is on the screen (background.js's "last"), so
//   the question, the strip and "End now" stay reachable; it comes back after "ended" or "withdrawn". Only a tab that
//   shows the Desk (not its sign-in page) gets the cover; every tab on the Desk's address is told when it goes. The
//   covered page asks again every few seconds and takes the cover off at "off" or without an answer, and a worker that
//   started again finds the Desk's tabs again.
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
  const STUCK_MS = 15000;       // an answered step of the sign-out, then no sign-in page: the kiosk restarts
  const STUCK = 'tc-offline-stuck';   // its tabs and when their step was answered (the PC's clock), for a new worker
  const START_PAGE = 'file:///usr/share/thinclient/pages/start.html';   // the kiosk's start page (tcsettings.PAGES_DIR)
  const KEY = 'tc-offline-copy';
  const SHOWN = 'tc-offline-shown';   // the cover was up when the worker ended: a new worker starts with it up
  const PARKED = 'tc-offline-parked'; // {tab: address} of the parked tabs, for a worker that starts again
  // The Desk's sign-out (place_holder.py's logout_url): where a parked tab goes that a new worker cannot place.
  const SIGN_OUT_PATH = '/api/method/erpnext_drive_integrations.portal.sso.finish_logout';
  const SCREEN = ['request', 'withdrawn', 'active', 'strip', 'ended'];   // Get help's, for our page too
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
  let signinHosts = [];   // the sign-in service's hosts (tailnet.signin_hosts)
  const settled = fetch(chrome.runtime.getURL('desk.json')).then((r) => r.json()).then((d) => {
    if (d && Array.isArray(d.signin_hosts)) signinHosts = d.signin_hosts.filter((x) => typeof x === 'string').map((x) => x.toLowerCase());
    const h = d && d.offline_hours;
    if (h !== undefined) hours = Number.isInteger(h) && h >= 0 && h <= MOST_HOURS ? h : 0;   // nonsense keeps nothing
  }).catch(() => {});

  // ---- the copy ----
  let copy = null;     // {inbox, tasks, user, at}; at: milliseconds since the PC started, sleep included
  let lostAt = null;   // clock() of the first failed test; null while the Desk answers
  let shown = false;   // the cover is up
  let clears = 0;      // raised by every clearing: a copy whose clock came after a clearing is not kept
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
  let savedParked = {}, savedStuck = {};
  const restored = !session ? Promise.resolve() : Promise.resolve().then(() => session.get([KEY, SHOWN, PARKED, STUCK])).then((got) => {
    if (got && got[SHOWN] === true) { shown = true; lostAt = clock() - AFTER_MS; }   // tested again at once (below)
    if (got && got[STUCK] && typeof got[STUCK] === 'object') savedStuck = got[STUCK];
    if (got && got[PARKED] && typeof got[PARKED] === 'object') savedParked = got[PARKED];
    const c = got && got[KEY];
    if (copy || !c || typeof c !== 'object') return;
    const inbox = lines(c.inbox), tasks = lines(c.tasks), user = userOf(c.user);
    if (inbox && tasks && user && Number.isSafeInteger(c.at)) copy = {inbox, tasks, user, at: c.at};
  }).catch(() => {});
  function clear(why) {
    clears += 1;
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
    const before = clears;
    await Promise.all([settled, restored]);
    if (before !== clears) return;
    if ((!inbox.length && !tasks.length) || !hours || !user) { clear(user ? '' : 'nobody'); return; }
    const at = await uptime();
    if (before !== clears) return;     // the sign-out, another person or Get help came first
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
  let fast = 0, late = 0, testing = null;
  const deskTabs = new Set();   // tabs whose top frame shows the Desk
  const deskSeen = new Set();   // tabs that showed any address of the Desk (its sign-in page too): the Desk's own tab
  const firsts = new Map();     // tab -> the 2 s timer before a failed first load goes to the start page
  const parked = new Map();     // Desk tabs on our page after a failed load: {url (where it goes back to), at}
  let backLater = 0;
  function saveParked() {
    if (!session) return;
    const all = {};
    for (const [tab, p] of parked) all[String(tab)] = p.url;
    try { (parked.size ? session.set({[PARKED]: all}) : session.remove(PARKED)).catch(() => {}); } catch (e) { /* memory */ }
  }
  function park(tab, url) { unstick(tab); parked.set(tab, {url, at: clock()}); saveParked(); }
  // A step of the sign-out answered with a page (an error of the server's, e.g. 500) and no sign-in page within
  // STUCK_MS: thinclient-profile-ctl signs out the PC's way, the kiosk restarts (design, 29 December 2026; the Windows
  // client, without a kiosk to restart, gives up after about five error answers). Each answered step starts it anew,
  // so a slow sign-out that works is not cut; the sign-in page, a failed load (tried again until it is answered) or a
  // closed tab stops it. Nothing goes with it: it can only sign out.
  const stuck = new Map();       // tab -> {timer, at (the PC's clock when the step was answered, or null)}
  function saveStuck() {
    if (!session) return;
    const all = {};
    for (const [tab, s] of stuck) if (Number.isSafeInteger(s.at)) all[String(tab)] = s.at;
    try { (Object.keys(all).length ? session.set({[STUCK]: all}) : session.remove(STUCK)).catch(() => {}); } catch (e) { /* memory */ }
  }
  function unstick(tab) { if (stuck.has(tab)) { clearTimeout(stuck.get(tab).timer); stuck.delete(tab); saveStuck(); } }
  function stick(tab, at, wait = STUCK_MS) {
    unstick(tab);
    const s = {at: null, timer: setTimeout(() => {
      stuck.delete(tab);
      saveStuck();
      if (port) port.postMessage({type: 'signout-stuck'});
    }, wait)};
    stuck.set(tab, s);
    if (at !== undefined) { s.at = at; saveStuck(); return; }
    uptime().then((ms) => { if (stuck.get(tab) === s && ms !== null) { s.at = ms; saveStuck(); } });
  }
  // A worker that started again picks up the 15 s where the last one left it (the PC's clock, which nobody can set).
  // Only for a tab that still shows a step of the sign-out; every other mark is dropped, so an old one can never
  // restart the kiosk in the next person's work (review of 2a14da9e8).
  async function restick(saved) {
    const now = await uptime();
    // The tabs' addresses as they are now, after the clock's answer (review of 93e596614)
    const urls = await new Promise((done) => chrome.tabs.query({}, (tabs) => {
      void chrome.runtime.lastError;
      done(new Map((tabs || []).map((t) => [t.id, t.url || ''])));
    }));
    for (const [key, at] of Object.entries(saved || {})) {
      const tab = Number(key);
      if (!Number.isSafeInteger(at) || !deskTabs.has(tab) || stuck.has(tab) || !signOut(urls.get(tab))) continue;
      stick(tab, at, now === null ? STUCK_MS : Math.max(0, Math.min(STUCK_MS, STUCK_MS - (now - at))));
    }
    saveStuck();
  }
  function unpark(tab) { if (parked.delete(tab)) saveParked(); }
  const web = (url) => { const u = typeof url === 'string' ? urlOf(url) : null; return !!u && (u.protocol === 'https:' || u.protocol === 'http:'); };
  const urlOf = (url) => { try { return new URL(url); } catch (e) { return null; } };
  const atDesk = (url) => {
    const u = deskOrigin && typeof url === 'string' ? urlOf(url) : null;
    return !!u && u.origin === deskOrigin && u.pathname !== '/login' && !u.pathname.startsWith('/login/');
  };
  const onDesk = (url) => { const u = deskOrigin && typeof url === 'string' ? urlOf(url) : null; return !!u && u.origin === deskOrigin; };
  // A step of the sign-out: on the Desk's address its finish_logout, Frappe's logout or the sign-in gate's sign_out
  // (portal/sso.py finish_logout redirects there); the sign-in service's end-session on any address. A load of one that
  // failed may have left a session alive.
  const signOut = (url) => {
    const u = web(url) ? urlOf(url) : null;
    if (!u) return false;
    if (/end-session/i.test(u.pathname)) return true;
    return u.origin === deskOrigin && /logout|sign_out/i.test(u.pathname);
  };
  const atLogin = (url) => {
    const u = onDesk(url) ? urlOf(url) : null;
    return !!u && (u.pathname === '/login' || u.pathname.startsWith('/login/'));
  };
  const atSignin = (url) => {
    const u = typeof url === 'string' ? urlOf(url) : null;
    const host = u ? u.hostname.toLowerCase() : '';
    return !!host && signinHosts.some((h) => host === h || host.endsWith('.' + h));
  };
  // Get help's question or a helper's view is on the screen (background.js keeps it in "last"): no cover over it.
  const helping = () => typeof last === 'object' && !!last && (last.type === 'request' || last.type === 'active');
  const covered = (tabId, url) => shown && !helping() && deskTabs.has(tabId) && atDesk(url) && !signOut(url);
  async function fromWorker() {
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
  // The same request made by a Desk page itself (desk-offline.js): true when it got any answer.
  function fromPage(tabId) {
    return new Promise((resolve) => {
      const timer = setTimeout(() => resolve(false), PROBE_MS + 500);
      chrome.tabs.sendMessage(tabId, {type: 'offline-probe', origin: deskOrigin}, {frameId: 0}, (reply) => {
        void chrome.runtime.lastError;
        clearTimeout(timer);
        resolve(!!reply && reply.up === true);
      });
    });
  }
  async function reachable() {
    const pages = [...deskTabs].filter((t) => !parked.has(t)).map(fromPage);
    const all = await Promise.all([fromWorker(), ...pages]);
    return all.some((up) => up);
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
    if (lost !== shown) {
      shown = lost;
      if (session) { try { (shown ? session.set({[SHOWN]: true}) : session.remove(SHOWN)).catch(() => {}); } catch (e) { /* memory */ } }
      tell();
    }
    if (lostAt === null) back();
  }
  // Parked tabs go back once the Desk answers, at least TEST_MS after their load failed.
  function back() {
    const now = clock();
    let wait = 0;
    for (const [tab, p] of [...parked]) {
      if (now - p.at < TEST_MS) { wait = Math.max(wait, TEST_MS - (now - p.at)); continue; }
      unpark(tab);
      const url = p.url || desk;
      if (url) chrome.tabs.update(tab, {url}, () => void chrome.runtime.lastError);
    }
    if (wait && !backLater) backLater = setTimeout(() => { backLater = 0; if (lostAt === null) back(); }, wait + 10);
  }
  // To every page on the Desk's address (desk-offline.js draws or removes the cover: on only in a Desk tab that shows
  // the Desk) and to our own page.
  function tell() {
    deskReady.then(() => {
      if (!deskOrigin) return;
      chrome.tabs.query({}, (tabs) => {
        void chrome.runtime.lastError;
        for (const t of tabs || []) {
          if (!onDesk(t.url)) continue;
          const msg = {type: 'offline-cover', origin: deskOrigin, on: covered(t.id, t.url), items: items()};
          chrome.tabs.sendMessage(t.id, msg, {frameId: 0}, () => void chrome.runtime.lastError);
        }
      });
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
      // 1 January 2027: "Load again" passes the Desk's tab through our loading.html (background.js): no leaving
      if (url.startsWith(PAGE) || url.startsWith('chrome-error:') || url.startsWith(chrome.runtime.getURL('loading.html'))) return;
      unfirst(e.tabId);
      unpark(e.tabId);
      // A step of the sign-out that answered with a page (an error of the server's too, e.g. 500): the person is
      // leaving, the copy goes; the tab stays the Desk's, so a later step that fails is tried again.
      if (deskTabs.has(e.tabId) && signOut(url)) { clear('left'); stick(e.tabId); return; }
      if (atLogin(url) || atSignin(url) || (!signinHosts.length && !onDesk(url))) unstick(e.tabId);   // the sign-in page
      if (onDesk(url)) {
        chrome.tabs.get(e.tabId, (tab) => {
          if (!chrome.runtime.lastError && tab && tab.openerTabId === undefined) deskSeen.add(e.tabId);
        });
      }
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
    // A step of the leaving is tried again after any failure but a stopped load or a refusal of ours (the Windows
    // client: "until it is answered"); a page of the Desk only after a failure for want of a connection. Chromium's own
    // error page never counts as loaded: its commit (chrome-error:) is passed over above, so the tab stays the Desk's.
    if (e.frameId !== 0 || e.error === 'net::ERR_ABORTED' || /^net::ERR_BLOCKED_BY_/.test(e.error || '')) return;
    Promise.all([deskReady, settled, found]).then(() => {
      if (!deskTabs.has(e.tabId)) { first(e); return; }
      const url = e.url || '';
      if (!web(url)) return;
      const leavingStep = signOut(url) || atLogin(url) || atSignin(url) || (!signinHosts.length && !onDesk(url));
      if (!leavingStep && !NET_ERRORS.has(e.error)) return;
      // The sign-out, the Desk's sign-in page or the sign-in service: the person was leaving; the copy goes first, and
      // the tab goes back to that same address (never to the Desk, which would sign the same person back in). Any
      // other address outside the Desk: the copy goes too, and the tab goes to the Desk.
      // without signin_hosts any address outside the Desk may be the sign-in service: the same address too
      const same = signOut(url) || atLogin(url) || atSignin(url) || (!signinHosts.length && !onDesk(url));
      if (same || !atDesk(url)) clear('left');
      park(e.tabId, same ? url : desk);
      chrome.tabs.update(e.tabId, {url: PAGE}, () => void chrome.runtime.lastError);
      void test();
    });
  });
  // A first load of the Desk that failed with no answer (the start page's test passed, then the network went; or the
  // next person's Desk after a sign-out), or, in the Desk's own tab, a load of the sign-in service (without
  // signin_hosts: any address outside the Desk) that failed so: back to the kiosk's start page, 2 s later, which shows
  // its own text ("Waiting for the network") and opens the Desk once it answers. It is handed only the Desk's start
  // address or its sign-in page, never the address that failed (a sign-in callback would be opened again). An answered
  // error page is the Desk's own; a window the Desk opened (it has an opener) and any other tab are left alone.
  function first(e) {
    const url = e.url || '';
    if (!NET_ERRORS.has(e.error) || !web(url)) return;
    const mine = onDesk(url) || (deskSeen.has(e.tabId) && (atSignin(url) || !signinHosts.length));
    if (!mine || !desk) return;
    // A step of the sign-out goes on with the sign-out, never to the Desk (review of 93e596614).
    const next = signOut(url) ? deskOrigin + SIGN_OUT_PATH : atLogin(url) ? deskOrigin + '/login' : desk;
    chrome.tabs.get(e.tabId, (tab) => {
      if (chrome.runtime.lastError || !tab || tab.openerTabId !== undefined) return;
      clearTimeout(firsts.get(e.tabId));
      firsts.set(e.tabId, setTimeout(() => {
        firsts.delete(e.tabId);
        chrome.tabs.update(e.tabId, {url: START_PAGE + '#next=' + encodeURIComponent(next)}, () => void chrome.runtime.lastError);
      }, TEST_MS));
    });
  }
  // A tab that shows another page meanwhile keeps it (no flicker to the start page).
  const unfirst = (tab) => { clearTimeout(firsts.get(tab)); firsts.delete(tab); };
  chrome.tabs.onRemoved.addListener((tab) => { deskTabs.delete(tab); deskSeen.delete(tab); unfirst(tab); unpark(tab); unstick(tab); });

  // The Desk's page (desk-offline.js) and our own page.
  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (!msg || typeof msg.type !== 'string' || !msg.type.startsWith('offline-') || sender.id !== chrome.runtime.id || !sender.tab) return;
    if (msg.type === 'offline-page-hello') {
      if ((sender.url || '').startsWith(PAGE)) {
        restored.then(() => reply({items: items()}));   // a worker that just woke reads the copy back first
        return true;
      }
      return;
    }
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    const fromDesk = () => !!deskOrigin && origin === deskOrigin && sender.frameId === 0;
    if (msg.type === 'offline-hello') {
      Promise.all([deskReady, restored, found]).then(() => reply(fromDesk() ? {on: covered(sender.tab.id, sender.url), items: items()} : null));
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

  // A worker that started again (Chromium ends an idle one) finds the Desk's tabs and our parked pages again.
  // A parked tab it cannot place goes to the sign-out, never to the Desk, and the copy goes.
  const found = Promise.all([deskReady, restored]).then(() => new Promise((done) => {
    if (!deskOrigin) { done(); return; }
    chrome.tabs.query({}, (tabs) => {
      void chrome.runtime.lastError;
      for (const t of tabs || []) {
        const url = t.url || '';
        if (onDesk(url) && t.openerTabId === undefined) deskSeen.add(t.id);
        if (url.startsWith(PAGE)) {
          if (!parked.has(t.id)) {
            const saved = savedParked[String(t.id)];
            if (!web(saved)) clear('left');
            park(t.id, web(saved) ? saved : deskOrigin + SIGN_OUT_PATH);
          }
        } else if (!atDesk(url) || t.openerTabId !== undefined) {
          continue;
        }
        deskTabs.add(t.id);
        deskEver = true;
      }
      done();
      void restick(savedStuck);
      restored.then(() => { if (deskEver || shown) void test(); });
    });
  }));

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
      // Get help's question or view came or went: the cover goes away for it and comes back after it (background.js
      // sets "last" before the next turn, when tell() reads it).
      if (['request', 'active', 'ended', 'withdrawn'].includes(msg.type)) tell();
      // our own page (offline.html) carries content.js too: it gets Get help's question and strip as every page does
      if (parked.size && SCREEN.includes(msg.type)) chrome.runtime.sendMessage(msg, () => void chrome.runtime.lastError);
      return false;
    },
  });
})();
