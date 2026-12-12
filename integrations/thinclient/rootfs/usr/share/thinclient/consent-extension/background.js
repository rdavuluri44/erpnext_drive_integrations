// The consent extension's link to the support gate (P194). Only this extension can reach the helper (native
// messaging, allowed for this extension's identity only); web pages cannot. Messages from the gate go to the page
// the person sees; their answer comes back only from a real click in the prompt (content.js checks isTrusted).
let port = null;
let last = null;   // the latest request or banner, so a page opened meanwhile shows it too
const tokenWaiters = [];   // P219: Desk pages waiting for the Web app's token

function connect() {
  port = chrome.runtime.connectNative('in.unformat.thinclient_consent');
  port.onMessage.addListener((msg) => {
    if (msg && msg.type === 'web-token') {   // P219: the answer to a Desk page's request, not for the screen
      const waiting = tokenWaiters.splice(0);
      waiting.forEach((reply) => reply(typeof msg.token === 'string' && msg.token ? {token: msg.token} : null));
      return;
    }
    last = (msg.type === 'ended' || msg.type === 'withdrawn') ? null : msg;
    chrome.tabs.query({}, (tabs) => tabs.forEach((t) => chrome.tabs.sendMessage(t.id, msg, () => void chrome.runtime.lastError)));
  });
  port.onDisconnect.addListener(() => {
    port = null;
    last = null;
    tokenWaiters.splice(0).forEach((reply) => reply(null));
    setTimeout(connect, 5000);
  });
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!sender.tab || sender.id !== chrome.runtime.id) return;
  if (msg && msg.type === 'hello') { reply(last); return; }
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
  if (port && msg && (msg.type === 'answer' || msg.type === 'end')) port.postMessage(msg);
});

connect();

// A page the thin client may not open (owner, 7 December 2026): the website a sign-out ends on, or an outside link.
// Instead of "This page is blocked", the tab goes back to the Desk, which shows the sign-in page when nobody is signed
// in. desk.json comes from the signed settings (thinclient-settings). At most three times a minute per tab, so a Desk
// that itself leads to a refused page never makes a loop (the refused page then stays).
let desk = '';
let deskOrigin = '';   // P219: the only page that gets the Web app's token
fetch(chrome.runtime.getURL('desk.json')).then((r) => r.json()).then((d) => {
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

// No second ordinary browser window (P194; owner, 11 December 2026: "block it"). On Chromium 156 Ctrl+N opens a
// "normal" window whose tab no page opened (no openerTabId); the Desk's own windows are "popup" windows opened by its
// page (window.open with a size: print view, sign-in), and a link or window.open without a size opens a tab in the same
// window. So a new normal window none of whose tabs a page opened is closed, unless it is the only normal window (the
// kiosk's own, at start). Its tabs may not be listed yet when the event comes: then it is looked at once more.
function closeKeyboardWindow(id, tries) {
  chrome.windows.getAll({populate: true}, (all) => {
    if (chrome.runtime.lastError || !all) return;
    const win = all.find((w) => w.id === id);
    if (!win || win.type !== 'normal' || all.filter((w) => w.type === 'normal').length < 2) return;
    const tabs = win.tabs || [];
    if (!tabs.length) {
      if (tries > 0) setTimeout(() => closeKeyboardWindow(id, tries - 1), 300);
      return;
    }
    if (tabs.some((t) => t.openerTabId !== undefined)) return;
    chrome.windows.remove(id, () => void chrome.runtime.lastError);
  });
}
chrome.windows.onCreated.addListener((w) => { if (w.type === 'normal') closeKeyboardWindow(w.id, 3); });
