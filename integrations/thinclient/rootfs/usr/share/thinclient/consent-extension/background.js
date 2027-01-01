// The consent extension's link to the support gate (P194). Only this extension can reach the helper (native
// messaging, allowed for this extension's identity only); web pages cannot. Messages from the gate go to the page
// the person sees; their answer comes back only from a real click in the prompt (content.js checks isTrusted).
let port = null;
let last = null;   // the latest request or banner, so a page opened meanwhile shows it too
// 1 January 2027 (a Desk that does not answer; below, at deskTaken): up here, as connect() uses them while loading
const DESK_ID = /^[A-Za-z0-9-]{1,64}$/;
const DESK_FRONTS = ['desk', 'browser'];
const DESK_RELOAD_MAX_MS = 10000;  // "Load again": our page did not come in the Desk's tab by then: it did not work
const deskReloads = new Map();     // the Desk's tab on its way through our page -> {timer, asked}
const deskKeys = {tab: null, taken: false, told: null, ctrlDown: 0, ctrlUp: 0, edges: 0, upAt: 0};
const DESK_UP_MS = 2000;           // a Ctrl release seen before its press came round counts only this long
const tokenWaiters = [];   // P219: Desk pages waiting for the Web app's token
const infoWaiters = [];    // 20 December 2026: Desk pages waiting for tc_desk and tc_version (their user menu)
// P258: the update notice ("An update is ready. Restart to finish it."): its state from thinclient-profile-ctl, asked
// every 30 seconds through the helper and sent to every page (update-notice.js draws it); "Restart now" waits for its
// answer here.
let update = null;
const restartWaiters = [];
// P281: a page's asks about the PC's shared Bluetooth (bluetooth.js), answered by the helper in order.
const btWaiters = [];
// P422 (owner, 1 January 2027): the phone code way on the sign-in page (phone-signin.js), for the top frame of a page
// on our own sign-in host only (desk.json's signin_hosts). The helper (thinclient-consent-host, tcphone's requests)
// answers each with the same type; nothing is pushed, the page asks:
//   "phone-offered" {wait}           -> {sign_in, listening} (listening: this PC's Bluetooth works and is on); an
//                                       unknown or off answer is sign_in false: exactly today's page
//   "phone-window"                   -> {show, seconds_left, place}: asked once a second while the page's line stands
//   "phone-typed" {characters, browser} -> {note, number} | {wait: true} | {code}
//   "phone-result"                   -> {note, number} | {wait: true} | {code} (after wait, once a second)
//   "phone-end" {end}, "phone-qr" {on} -> nothing the page needs
// and one the background answers itself: "phone-forget" -> {forgotten}: after an unclear end of the page's sign-in,
// the sign-in service's cookies of the sender's host (and its subdomains, never a parent domain) are removed, with
// chrome.cookies; false when the extension has no cookies permission for that host (the manifest gives none today).
// The note and N pass through here unread, to the page that asked, and are kept and logged nowhere.
const phoneOfferedWaiters = [];
const phoneWindowWaiters = [];
const phoneTypedWaiters = [];
const phoneResultWaiters = [];
const PHONE_CODE = /^[2-9A-HJKMNP-Z]{2}$/;   // the code's 31 characters: 2 to 9, A to Z without I, L and O
const PHONE_ENDS = ['signed_in', 'other_way', 'failed'];
let signinHosts = [];
// 22 December 2026 (owner: "give speaker icon to left of time / with dropdown volume ctrl with zero as mute"): the Desk
// page's asks about the sound level (content.js passes them on), answered by the helper in order.
const volumeWaiters = [];
// P198 (agreed with the Desk's team, 25 December 2026): Lock and Switch off in the person's menu, for the Desk's own page
// only (its origin, as the token); the helper answers {type: 'lock' | 'switch-off', ok, error?} in order.
const lockWaiters = [];
const switchWaiters = [];
// 28 December 2026 (tcabove.py): the Desk's popups over the Web window; the helper answers {type: 'over', ok, code?} in
// order. overTab: the Desk's tab whose popup is over the Web window, so a new document there ends it.
const overWaiters = [];
let overTab = null;
// 28 December 2026 (tcbox.py): the message boxes open in the Desk's window, one entry per frame (box.js's line from that
// frame: the browser closes it when the frame goes, and its entry goes with it). The helper is told of every "open"
// (with the kind, the place and whether a support question or view is on), and "closed" when the last one closed.
// Every page of this window counts, whatever its address (review of 28 December 2026): this extension runs in the
// kiosk window only. The place is a word, never an address: "desk" (the Desk's own address at the top), "embedded" (a
// frame of another address than its top) or "local" (any other page: the start page, a page of ours on this computer).
const boxFrames = new Map();
const BOX_KINDS = ['alert', 'confirm', 'prompt', 'leave'];
function supportBusy() { return !!(last && (last.type === 'request' || last.type === 'active')); }
function boxTell(open, mark) {
  if (!port) return;
  port.postMessage(open ? {type: 'box', open: true, kind: mark.kind, place: mark.place, support: supportBusy()}
    : {type: 'box', open: false});
}
function originOf(url) {
  try { return url ? new URL(url).origin : ''; } catch (e) { return ''; }
}
function boxPlace(sender) {
  const top = originOf(sender.tab && sender.tab.url);
  if (sender.frameId && originOf(sender.url) !== top) return 'embedded';
  return deskOrigin && top === deskOrigin ? 'desk' : 'local';
}
// a box still open is told again: when the helper is back, and when a support question or view ended; with none open,
// "closed" is told (one sent while the helper was away was lost: review of 29 December 2026)
function boxAgain() {
  const first = boxFrames.values().next();
  if (!first.done) boxTell(true, first.value);
  else if (netTold) boxTell(true, netTold.mark);
  else boxTell(false);
}
chrome.runtime.onConnect.addListener((line) => {
  if (line.name === 'thinclient-print' && line.sender && line.sender.id === chrome.runtime.id) {
    faultPrintLine(line);   // P198: a print window, for the fault watch only
    return;
  }
  if (line.name !== 'thinclient-box' || !line.sender || line.sender.id !== chrome.runtime.id) return;
  let gone = false;   // the frame went before its mark was read (deskReady)
  line.onMessage.addListener((msg) => {
    deskReady.then(() => {
      if (gone || !msg || typeof msg.open !== 'boolean' || !BOX_KINDS.includes(msg.kind)) return;
      if (msg.open) {
        const mark = {kind: msg.kind, place: boxPlace(line.sender)};
        if (msg.kind === 'leave' && line.sender.tab) deskReloadAsked(line.sender.tab.id);   // 1 January 2027
        boxFrames.set(line, mark);
        boxTell(true, mark);
      } else if (boxFrames.delete(line) && !boxFrames.size && !netTold) {
        boxTell(false);
      }
    });
  });
  line.onDisconnect.addListener(() => {
    gone = true;
    if (boxFrames.delete(line) && !boxFrames.size && !netTold) boxTell(false);
  });
});
// 29 December 2026 (review of the freeze): the net under the marks, which needs nothing of the page. A page can lose
// box-main.js's watch (document.open(), document.write() on a finished page, a function kept from a fresh about:blank
// frame), and a box then stops the Desk unseen. So every NET_EVERY the background asks every frame of this window,
// by its document (alive.js answers at once; a page that stands still cannot). A frame that answered before and has
// not answered for NET_DEAF is told as a box of no known kind ("other"), once for each silent spell. thinclient-web-ctl
// acts on it only while the Browser is in front, as on any box (the lock, Guest and a support question first; the keys
// off; the Browser back afterwards). When it answers again, or its page has gone, "closed" goes (unless a marked box is
// still open). Every page that stands still counts, a box or a page busy for that long: either way the Desk comes
// forward. A frame that never answered (a page alive.js does not reach, or one busy from its start) is not counted.
// With two silent frames, "closed" goes only when none is left. A top frame that refuses the question three times in a
// row (none of our scripts in that page) is said once in the log.
// After a round that came late (this worker or the computer stood still), the silence is counted from then on.
// Whether the page is hidden does not matter. Silent while box-main.js has marked a box (that one is told already).
// This is the one heartbeat: the fault reports' "hung" (after 15 s, the top frame and the editor, no box, no print)
// is counted in this round (faultHung). Nothing of the page is sent.
const NET_EVERY = 2000;
const NET_DEAF = 6000;
const netDocs = new Map();   // documentId -> {tabId, top, place, answered, since: when the question still out was sent;
                             // for the fault reports: frameId, part, hidden, hung, calm (faultHung)}
let netTold = null;          // {id, mark} of the silent document told
let netLast = null;          // when the last round ran
const netRefused = new Map();   // tabId -> refusals in a row of its top frame (no alive.js there: a page without our
                                // scripts), told once as one log line at NET_REFUSED
const NET_REFUSED = 3;
function netAsk(id, doc) {
  doc.since = performance.now();
  chrome.tabs.sendMessage(doc.tabId, {type: 'tc-alive'}, {documentId: id}).then((a) => {
    if (doc.top) netRefused.set(doc.tabId, 0);
    if (netDocs.get(id) !== doc) return;
    doc.answered = true;
    doc.since = null;
    doc.hidden = !!(a && a.hidden);
    if (doc.hung) {                    // P198 fault reports: it answers again
      doc.hung = false;
      faultTell({what: 'back', part: doc.part});
    }
  }, () => {   // a no is an answer too: that document has gone, or has none of our scripts
    netDocs.delete(id);
    if (!doc.top) return;
    const n = (netRefused.get(doc.tabId) || 0) + 1;
    netRefused.set(doc.tabId, n);
    if (n === NET_REFUSED && port) port.postMessage({type: 'box-note', note: 'no-script'});
  });
}
async function netRound() {
  let tabs = [];
  try { tabs = (await chrome.tabs.query({})) || []; } catch (e) { tabs = []; }
  const seen = new Set();
  for (const tab of tabs) {
    let frames = [];
    try { frames = (await chrome.webNavigation.getAllFrames({tabId: tab.id})) || []; } catch (e) { frames = []; }
    for (const f of frames) {
      if (!f.documentId) continue;
      seen.add(f.documentId);
      let doc = netDocs.get(f.documentId);
      if (!doc) {
        doc = {tabId: tab.id, top: f.frameId === 0, place: boxPlace({frameId: f.frameId, url: f.url, tab}),
               answered: false, since: null,
               frameId: f.frameId, part: faultPart(f.url, f.frameId), hidden: false, hung: false, calm: null};
        netDocs.set(f.documentId, doc);
      }
    }
  }
  for (const id of [...netDocs.keys()]) if (!seen.has(id)) netDocs.delete(id);
  const now = performance.now();   // the answers came in between the rounds: looked at before the next questions
  if (netLast !== null && now - netLast > 3 * NET_EVERY) {
    for (const doc of netDocs.values()) if (doc.since !== null) doc.since = now;
  }
  netLast = now;
  let silent = null;
  for (const [id, doc] of netDocs) {
    if (doc.answered && doc.since !== null && now - doc.since >= NET_DEAF) { silent = {id, doc}; break; }
  }
  if (netTold && !(netDocs.has(netTold.id) && netDocs.get(netTold.id).since !== null)) {
    if (silent) {
      netTold = {id: silent.id, mark: netTold.mark};    // another frame is still silent: the same spell goes on
    } else {
      netTold = null;                                   // it answers again, or its page has gone
      if (!boxFrames.size) boxTell(false);
    }
  }
  if (silent && !netTold) {
    netTold = {id: silent.id, mark: {kind: 'other', place: silent.doc.place}};
    if (!boxFrames.size) boxTell(true, netTold.mark);
  }
  faultHung(now);                                       // P198 fault reports: the same round's "hung"
  for (const [id, doc] of netDocs) if (doc.since === null) netAsk(id, doc);   // one question at a time: no pile
}
setInterval(() => { netRound().catch(() => {}); }, NET_EVERY);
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

// Get help (owner, 26 December 2026; CONTRACT section 17). From the gate: the question ("request"), "withdrawn",
// "active" (the strip), "strip" {covered} (its text), "ended" go to every page (content.js draws them); "cover-ok",
// "support-state" and "support-ended" go to the Desk's own page only (desk-support.js hands them to it). From the Desk's
// page: "support-open", "cover" and "support-close", to the gate. Nothing else from the gate reaches a page.
const SCREEN = ['request', 'withdrawn', 'active', 'strip', 'ended'];
const DESK_ONLY = ['cover-ok', 'support-state', 'support-ended', 'report-taken', 'report-state'];   // + P107
const SUPPORT_FROM_DESK = ['support-open', 'cover', 'support-close'];
const MAX_BOXES = 32;
const MAX_COORD = 100000;
// The tabs whose Desk page handed a view over. When such a tab's top frame commits a new document (a load or a reload;
// not an in-page history change, which keeps the page) or the tab closes, the gate gets support-close at once: it
// covers everything and ends the view, so the next page in that tab is never seen. desk-support.js also sends it on
// pagehide; whichever comes first counts, and a second one changes nothing.
const supportTabs = new Set();
// P198: the Desk page's last look ({tab, look}), sent again when the helper reconnects; forgotten when its tab gets a new
// document or closes (the next page sends its own; the Desk's sign-out loads the sign-in page in that tab), so an old
// page's look never comes back after the sign-out.
let lastLook = null;
function supportGone(tabId) {
  if (!supportTabs.delete(tabId)) return;
  if (port) port.postMessage({type: 'support-close'});
}
// The Desk's message for the gate, checked and rebuilt with only its own fields, or null (as desk-support.js checks it).
function supportShape(m) {
  if (m.type === 'support-open') {
    return typeof m.view === 'string' && /^[0-9a-f]{32}$/.test(m.view) ? {type: 'support-open', view: m.view} : null;
  }
  if (m.type === 'support-close') return {type: 'support-close'};
  if (m.type !== 'cover' || !Number.isSafeInteger(m.seq) || m.seq < 0 || typeof m.all !== 'boolean') return null;
  if (m.all) return {type: 'cover', seq: m.seq, all: true, boxes: []};
  if (!Array.isArray(m.boxes) || m.boxes.length > MAX_BOXES) return null;
  const num = (n) => typeof n === 'number' && Number.isFinite(n) && Math.abs(n) <= MAX_COORD;
  const boxes = [];
  for (const b of m.boxes) {
    if (!Array.isArray(b) || b.length !== 4 || !b.every(num) || b[2] < 0 || b[3] < 0) return null;
    boxes.push([b[0], b[1], b[2], b[3]]);
  }
  return {type: 'cover', seq: m.seq, all: false, boxes};
}
// P107 "Report error": the Desk's report, rebuilt with only its own fields, or null (as desk-support.js checks it).
// Everything grey unless all is exactly false with at most 32 boxes of four numbers; at most 32 labels, else none.
const REPORT_KINDS = ['page_not_open', 'sign_in_failed', 'start_failed', 'other'];
function reportShape(m) {
  if (m.type !== 'report' || typeof m.id !== 'string' || !/^[0-9a-f]{32}$/.test(m.id) || !REPORT_KINDS.includes(m.kind)) return null;
  const num = (n) => typeof n === 'number' && Number.isFinite(n) && Math.abs(n) <= MAX_COORD;
  const box = (b) => Array.isArray(b) && b.length === 4 && b.every(num) && b[2] >= 0 && b[3] >= 0 ? [b[0], b[1], b[2], b[3]] : null;
  const out = {type: 'report', id: m.id, kind: m.kind, page: typeof m.page === 'string' ? m.page.slice(0, 60) : 'unknown',
               all: true, boxes: [], labels: [], message_box: null};
  if (typeof m.code === 'string') out.code = m.code.slice(0, 40);
  if (typeof m.message === 'string') out.message = m.message.slice(0, 300);
  if (m.all === false && Array.isArray(m.boxes) && m.boxes.length <= MAX_BOXES) {
    const boxes = m.boxes.map(box);
    if (boxes.every(Boolean)) { out.all = false; out.boxes = boxes; }
  }
  if (Array.isArray(m.labels) && m.labels.length <= MAX_BOXES) {
    out.labels = m.labels.filter((l) => l && typeof l === 'object' && typeof l.text === 'string' && l.text.length >= 1 &&
      l.text.length <= 40 && box(l.box)).map((l) => ({text: l.text, box: box(l.box)}));
  }
  if (m.message_box !== undefined && m.message_box !== null) out.message_box = box(m.message_box);
  // the names the Desk knows (contract version 4): for cleaning only (the log, the error sentence), never kept or sent
  if (Array.isArray(m.names)) out.names = m.names.slice(0, 200).filter((n) => typeof n === 'string' && n.length >= 1 && n.length <= 80);
  // when the press reached desk-support.js (its own Date.now()): for the picture's deadline only, never kept or sent
  if (typeof m.at === 'number' && Number.isFinite(m.at)) out.at = m.at;
  return out;
}
// A gate message for the Desk's page: to the top frame of every tab that shows the Desk's address. took(): once, when
// a Desk page posted it to itself after its own hello (desk-support.js answers {posted: true} then).
function toDeskPage(msg, took) {
  let once = !took;
  deskReady.then(() => {
    if (!deskOrigin) return;
    chrome.tabs.query({}, (tabs) => (tabs || []).forEach((t) => {
      if (!(t.url || '').startsWith(deskOrigin + '/') && t.url !== deskOrigin) return;
      chrome.tabs.sendMessage(t.id, {type: 'support-to-desk', origin: deskOrigin, message: msg}, {frameId: 0}, (answer) => {
        void chrome.runtime.lastError;
        if (!once && answer && answer.posted === true) { once = true; took(); }
      });
    }));
  });
}
// P107 (contract section 24, 1 January 2027): the end of a report (sent with its case, or failed) that a Desk page of
// the person took is not kept any more by thinclient-faults (which checks that it is that person's); one that no Desk
// page took is told again after the person's next Desk has loaded (report-back).
function reportToDesk(msg) {
  const end = msg.type === 'report-state' && (msg.state === 'sent' || msg.state === 'failed') &&
    typeof msg.id === 'string' && /^[0-9a-f]{32}$/.test(msg.id);
  toDeskPage(msg, end ? () => { if (port) port.postMessage({type: 'report-heard', ids: [msg.id]}); } : null);
}

function connect() {
  port = chrome.runtime.connectNative('in.unformat.thinclient_consent');
  port.onMessage.addListener((msg) => {
    // P198 (29 December 2026): the last copy's clock, and Get help's start, which clears it (offline.js)
    if (msg && typeof tcOffline === 'object' && tcOffline.fromHost(msg)) return;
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
    if (msg && msg.type === 'phone-offered') {   // P422: the helper's last "offered" answer
      const reply = phoneOfferedWaiters.shift();
      if (reply) reply({sign_in: msg.sign_in === true, listening: msg.listening === true});
      return;
    }
    if (msg && msg.type === 'phone-window') {    // P422: whether a start was heard, and its seconds
      const reply = phoneWindowWaiters.shift();
      if (reply) reply(phoneWindow(msg));
      return;
    }
    if (msg && msg.type === 'phone-typed') {     // P422: the answer to the typed characters
      const reply = phoneTypedWaiters.shift();
      if (reply) reply(phoneAnswer(msg.result, msg));
      return;
    }
    if (msg && msg.type === 'phone-result') {    // P422: after "wait"
      const reply = phoneResultWaiters.shift();
      if (reply) reply(phoneAnswer(msg.state === 'waiting' ? 'wait' : msg.state, msg));
      return;
    }
    if (msg && (msg.type === 'phone-end' || msg.type === 'phone-qr')) return;   // P422: nothing to pass on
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
    if (msg && msg.type === 'over') {   // 28 December 2026: a Desk popup over the Web window
      const reply = overWaiters.shift();
      if (reply) reply(msg.ok === true ? {ok: true} : {ok: false, code: 'not_now'});
      return;
    }
    if (msg && msg.type === 'update-restart') {   // P258: the answer to "Restart now"
      const reply = restartWaiters.shift();
      if (reply) reply(msg);
      if (msg.ok) askUpdate();
      return;
    }
    if (msg && msg.type === 'desk-key') { deskKeyFromWeb(msg.key, msg.id, msg.front); return; }   // 28 December 2026: the Web window's keys
    if (msg && msg.type === 'desk-reload') { deskReload(); return; }   // 1 January 2027: "Load again" (below)
    if (msg && msg.type === 'desk-typed') { deskTypedFromWeb(msg.text); return; }   // and the letters after Alt+Space
    if (msg && DESK_ONLY.includes(msg.type)) { reportToDesk(msg); return; }   // Get help, P107: the Desk's page only
    if (!msg || !SCREEN.includes(msg.type)) return;   // nothing else reaches a page
    if (msg.type === 'strip') {
      // Get help: the page was covered or shown again; the strip switches its text, and a page opened meanwhile too
      if (typeof msg.covered !== 'boolean') return;
      if (last && last.type === 'active') last = Object.assign({}, last, {covered: msg.covered});
    } else {
      const busy = supportBusy();
      last = (msg.type === 'ended' || msg.type === 'withdrawn') ? null : msg;
      if (busy && !supportBusy()) boxAgain();   // 28 December 2026 (tcbox.py): a box waiting for the question's end
      if (busy !== supportBusy()) deskKeysTell();   // 1 January 2027: no box for a Desk not answering meanwhile
    }
    tellTabs(msg);
  });
  port.onDisconnect.addListener(() => {
    port = null;
    last = null;
    tokenWaiters.splice(0).forEach((reply) => reply(null));
    infoWaiters.splice(0).forEach((reply) => reply({retry: true}));   // the page asks again
    restartWaiters.splice(0).forEach((reply) => reply(null));
    btWaiters.splice(0).forEach((reply) => reply(null));
    phoneOfferedWaiters.splice(0).forEach((reply) => reply(null));   // P422: no answer: exactly today's page
    phoneWindowWaiters.splice(0).forEach((reply) => reply(null));    // no field
    phoneTypedWaiters.splice(0).forEach((reply) => reply(null));     // and nobody signed in
    phoneResultWaiters.splice(0).forEach((reply) => reply(null));
    volumeWaiters.splice(0).forEach((reply) => reply(null));
    lockWaiters.splice(0).forEach((reply) => reply({ok: false, error: 'failed'}));
    switchWaiters.splice(0).forEach((reply) => reply({ok: false, error: 'failed'}));
    overWaiters.splice(0).forEach((reply) => reply({ok: false, code: 'not_now'}));
    overTab = null;
    setTimeout(connect, 5000);
  });
  if (lastLook) port.postMessage(lastLook.look);   // P198: a look that came while the helper was away
  deskKeys.told = null;
  deskKeysTell(true);   // 1 January 2027: whether the Desk answers key-taken, always (also "not": a worker started anew)
  boxAgain();   // 28 December 2026 (tcbox.py): a box still open in the Desk while the helper was away
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (!sender.tab || sender.id !== chrome.runtime.id) return;
  if (msg && ctrlWordsMessage(msg, sender, reply)) return;   // 28 December 2026: the Desk's keys (below)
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
  if (msg && typeof msg.type === 'string' && msg.type.startsWith('phone-')) {   // P422
    deskReady.then(() => phoneFromPage(msg, sender, reply));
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
  if (msg && msg.type === 'over') {
    // 28 December 2026 (tcabove.py): a Desk popup over the Web window, from the Desk's own page and its top frame only
    // (content.js turned the box into screen pixels); the shape is checked again here and in the helper. Any other
    // page gets nothing and the helper is not asked.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    const box = Array.isArray(msg.box) && msg.box.length === 4 && msg.box.every(Number.isSafeInteger) ? msg.box : null;
    deskReady.then(() => {
      if (!deskOrigin || origin !== deskOrigin || sender.frameId !== 0 || typeof msg.on !== 'boolean') { reply(null); return; }
      if (!port || (msg.on && !box)) { reply({ok: false, code: 'not_now'}); return; }
      overTab = msg.on ? sender.tab.id : null;
      overWaiters.push(reply);
      port.postMessage(msg.on ? {type: 'over', on: true, box} : {type: 'over', on: false});
    });
    return true;   // the answer comes later
  }
  if (msg && (msg.type === 'desk-taken' || msg.type === 'key-taken')) {
    // 1 January 2027 (CONTRACT section 9): desk-link.js, from the Desk's own page and its top frame only
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      if (!deskOrigin || origin !== deskOrigin || sender.frameId !== 0 || !sender.tab) return;
      if (msg.type === 'desk-taken') deskTaken(sender.tab.id, msg.taken === true, sender.url || '');
      else if (deskKeys.tab === sender.tab.id && typeof msg.id === 'string' && DESK_ID.test(msg.id) && port) {
        port.postMessage({type: 'key-taken', id: msg.id});
      }
    });
    return;
  }
  if (msg && msg.type === 'desk-over') {
    // 28 December 2026 (tcabove.py): the Desk's hello named "over-1228" or not (desk-link.js), from the Desk's own page
    // and its top frame only; to the helper and so to thinclient-web-ctl (Ctrl+` in the Web window then leaves it shown).
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      if (port && deskOrigin && origin === deskOrigin && sender.frameId === 0 && typeof msg.on === 'boolean') {
        port.postMessage({type: 'desk-over', on: msg.on, keys: msg.keys === true});   // keys: "keys-1228" (Alt keys)
      }
    });
    return;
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
  if (msg && msg.type === 'tc-look') {
    // P198 (28 December 2026): the person's colour and mode, from the Desk's own page and its top frame only (desk-look.js);
    // only a name's shape, light or dark and the page's user go on, to the helper and so to thinclient-web-ctl, which
    // keeps the look only for that person's open Work session. Any other page is dropped.
    // The last one is kept for its tab while that tab's page stays, and sent again when the helper reconnects.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      if (deskOrigin && origin === deskOrigin && sender.frameId === 0 && typeof msg.colour === 'string' &&
          /^[a-z]{1,20}$/.test(msg.colour) && typeof msg.dark === 'boolean' && typeof msg.user === 'string' &&
          msg.user.trim() && msg.user.length <= 254) {
        lastLook = {tab: sender.tab && sender.tab.id,
                    look: {type: 'tc-look', colour: msg.colour, dark: msg.dark, user: msg.user.trim()}};
        if (port) port.postMessage(lastLook.look);
      }
    });
    return;
  }
  if (msg && msg.type === 'is-desk') {
    // P198: desk-link.js greets the Desk only in the Desk's own page (the same origin check as the token's).
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => reply(deskOrigin && origin === deskOrigin && !sender.frameId ? {desk: true, origin} : null));
    return true;   // the answer comes later
  }
  if (msg && msg.type === 'frame-status') {
    // P107 (contract section 24): frame-status.js in a frame the server answered with 500 or above.
    if (sender.tab && Number.isInteger(msg.status) && msg.status >= 500 && msg.status <= 599) {
      const tabId = sender.tab.id, frameId = sender.frameId;
      chrome.webNavigation.getFrame({tabId, frameId}, (f) => {
        if (chrome.runtime.lastError || !f) return;
        // the frame's own address (a sandboxed frame's sender.origin is "null"), and its own name (frame-status.js)
        frameFailed(tabId, frameId, f.parentFrameId, f.url || sender.url, 'SERVER_ERROR', msg.frame);
      });
    }
    return;
  }
  if (msg && msg.type === 'report-back') {
    // P107 (contract section 24, 1 January 2027): the Desk's own page has loaded (desk-support.js, at its first
    // hello): the helper tells it the state of each report of the person signed in whose end no Desk heard yet.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      if (port && deskOrigin && origin === deskOrigin && sender.frameId === 0) port.postMessage({type: 'report-back'});
    });
    return;
  }
  if (msg && msg.type === 'report') {
    // P107 "Report error": from the Desk's own page and its top frame only, as Get help's messages, then to the helper
    // (which hands it to thinclient-faults). report-taken and report-state come back to the Desk's page only.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      const out = reportShape(msg);
      if (!port || !out || !deskOrigin || origin !== deskOrigin || sender.frameId !== 0) return;
      port.postMessage(out);
    });
    return;
  }
  if (msg && SUPPORT_FROM_DESK.includes(msg.type)) {
    // Get help (CONTRACT section 17): from the Desk's own page (desk.json's address) and its top frame only, checked
    // again here in its shape, then to the gate. Any other page or frame is dropped and the helper never sees it.
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      const out = supportShape(msg);
      if (!port || !out || !deskOrigin || origin !== deskOrigin || sender.frameId !== 0) return;
      const tab = sender.tab && sender.tab.id;
      if (out.type === 'support-open' && tab !== undefined) supportTabs.add(tab);
      if (out.type === 'support-close') supportTabs.delete(tab);
      port.postMessage(out);
    });
    return;
  }
  // The person's answer and End now (content.js sends them only for a real click), rebuilt with their own fields only.
  if (port && msg && msg.type === 'answer' && (msg.answer === 'accept' || msg.answer === 'decline')) {
    port.postMessage({type: 'answer', id: msg.id, answer: msg.answer});
  } else if (port && msg && msg.type === 'end') {
    port.postMessage({type: 'end'});
  }
});

connect();
askUpdate();
setInterval(askUpdate, 30000);   // P258

// A page the thin client may not open (owner, 7 December 2026): the website a sign-out ends on, or an outside link.
// In the Desk's own window, instead of "This page is blocked", the tab goes back to the Desk, which shows the sign-in
// page when nobody is signed in. desk.json comes from the signed settings (thinclient-settings). At most three times a
// minute per tab, so a Desk that itself leads to a refused page never makes a loop (the refused page then stays).
// P198 (owner, 25 December 2026; the way out now that Alt+F4 does nothing): a window the Desk opened (any window but
// the Desk's own) whose page was refused in its top frame is closed when it never showed an allowed page, and the
// Desk is told (desk-link.js: {source: 'thinclient', type: 'blocked'}, no address, only when the Desk announced
// "blocked"); one that already showed a page goes back (at most three times a minute, then it closes too). Only the
// top frame counts: a refused frame inside a page closes nothing. The Desk's own window is never closed. Before, every
// such tab was sent to the Desk's address, which made a second Desk in the extra window.
let desk = '';
let deskOrigin = '';   // P219: the only page that gets the Web app's token
// P198 (CONTRACT section 10): the hosts of our own sites (tcsettings.own_hosts: the Desk's host, allowed_hosts, each
// with its subdomains, and media.hosts); a link to one of them opens in the running Desk. An older desk.json has none.
let ownHosts = [];
const deskReady = fetch(chrome.runtime.getURL('desk.json')).then((r) => r.json()).then((d) => {
  desk = (d && d.desk) || '';
  try { deskOrigin = desk ? new URL(desk).origin : ''; } catch (e) { deskOrigin = ''; }
  ownHosts = (d && Array.isArray(d.own_hosts) ? d.own_hosts : [])
    .filter((h) => typeof h === 'string' && /^[a-z0-9.-]{1,253}$/.test(h) && h.includes('.')).slice(0, 60);
  // P422: our own sign-in hosts (tailnet.signin_hosts), the only pages whose passkey step may be held
  signinHosts = (d && Array.isArray(d.signin_hosts) ? d.signin_hosts : [])
    .filter((h) => typeof h === 'string' && /^[a-z0-9.-]{1,253}$/i.test(h) && h.includes('.')).map((h) => h.toLowerCase())
    .slice(0, 10);
}).catch(() => {});

// P422: whether a sender is the top frame of a page on our own sign-in host's flow pages (/if/flow/...)
function phonePage(sender) {
  if (!sender || sender.frameId !== 0 || !sender.tab) return false;
  try {
    const u = new URL(sender.url);
    return u.protocol === 'https:' && signinHosts.includes(u.hostname.toLowerCase()) && /^\/if\/flow\//.test(u.pathname);
  } catch (e) {
    return false;
  }
}
// The helper's answer to typed characters (its "result") or after "wait" (its "state"), with only its own fields:
// "note" with a good note and N -> {note, number}; "wait" -> {wait: true}; any other word (a refusal, busy, failed,
// none, ended) -> {code}; null for anything else.
function phoneAnswer(word, msg) {
  if (word === 'note') {
    if (typeof msg.note === 'string' && msg.note.length >= 1 && msg.note.length <= 1000 &&
        typeof msg.number === 'string' && /^[0-9a-f]{16}$/.test(msg.number)) {
      return {note: msg.note, number: msg.number};
    }
    return null;
  }
  if (word === 'wait') return {wait: true};
  if (typeof word === 'string' && /^[a-z_]{1,32}$/.test(word)) return {code: word};
  return null;
}
// P422: the sign-in service's cookies of the sender's own host, removed (its own host and subdomains only: getAll's
// domain; a parent domain's cookies, which other sites of ours may share, stay). Only with the cookies permission.
function phoneForget(sender, reply) {
  let host = '';
  try { host = new URL(sender.url).hostname.toLowerCase(); } catch (e) { host = ''; }
  if (!host || !signinHosts.includes(host) || !chrome.cookies || typeof chrome.cookies.getAll !== 'function') {
    reply({forgotten: false});
    return;
  }
  chrome.cookies.getAll({domain: host}, (cookies) => {
    void chrome.runtime.lastError;
    const list = (cookies || []).filter((c) => c && typeof c.name === 'string' && typeof c.domain === 'string' &&
      (c.domain.replace(/^\./, '') === host || c.domain.endsWith('.' + host)));
    let left = list.length;
    if (!left) { reply({forgotten: true}); return; }
    list.forEach((c) => {
      const url = 'https://' + c.domain.replace(/^\./, '') + (c.path || '/');
      chrome.cookies.remove({url, name: c.name, storeId: c.storeId}, () => {
        void chrome.runtime.lastError;
        left -= 1;
        if (!left) reply({forgotten: true});
      });
    });
  });
}
// Whether the field shows on this sign-in page now: place "out" only (a locked desk's field is the lock's own).
function phoneWindow(msg) {
  const s = msg.seconds_left;
  const show = msg.show === true && msg.place === 'out' && Number.isInteger(s) && s > 0 && s <= 60;
  return {show, seconds_left: show ? s : 0};
}
function phoneFromPage(msg, sender, reply) {
  if (!phonePage(sender)) { reply(null); return; }     // any other page: exactly as today
  if (msg.type === 'phone-offered') {
    if (!port) { reply(null); return; }
    phoneOfferedWaiters.push((a) => reply(a ? Object.assign({desk}, a) : null));
    port.postMessage({type: 'phone-offered', wait: msg.wait === true});
    return;
  }
  if (msg.type === 'phone-window' || msg.type === 'phone-result') {
    if (!port) { reply(null); return; }
    (msg.type === 'phone-window' ? phoneWindowWaiters : phoneResultWaiters).push(reply);
    port.postMessage({type: msg.type});
    return;
  }
  if (msg.type === 'phone-typed') {
    if (!port || typeof msg.characters !== 'string' || !PHONE_CODE.test(msg.characters) ||
        typeof msg.browser !== 'string' || !/^[0-9a-f]{32}$/.test(msg.browser)) { reply(null); return; }
    phoneTypedWaiters.push(reply);
    port.postMessage({type: 'phone-typed', characters: msg.characters, browser: msg.browser});
    return;
  }
  if (msg.type === 'phone-forget') { phoneForget(sender, reply); return; }
  if (msg.type === 'phone-end' && PHONE_ENDS.includes(msg.end)) {
    if (port) port.postMessage({type: 'phone-end', end: msg.end});
  } else if (msg.type === 'phone-qr' && typeof msg.on === 'boolean') {
    if (port) port.postMessage({type: 'phone-qr', on: msg.on});
  }
  reply(null);
}
const BLOCKED = 'net::ERR_BLOCKED_BY_ADMINISTRATOR';
const backs = new Map();
function withinThree(tabId) {
  const now = Date.now();
  const recent = (backs.get(tabId) || []).filter((t) => now - t < 60000);
  if (recent.length >= 3) return false;
  recent.push(now);
  backs.set(tabId, recent);
  return true;
}

// P198: the tabs that showed an allowed page in their top frame (a refused page is reported as an error, never as a
// commit). Kept in memory: the native helper's open port keeps this worker running; the oldest are dropped past 500.
const shown = new Set();
chrome.webNavigation.onCommitted.addListener((e) => {
  faultMoved(e.tabId, e.frameId);              // P198 fault reports: a new page in that frame is no crash
  if (e.frameId === 0) supportGone(e.tabId);   // Get help: a new document in the Desk's tab, whatever its address
  if (e.frameId === 0) overGone(e.tabId);      // 28 December 2026: a popup over the Web window ends with its page
  if (e.frameId === 0 && lastLook && lastLook.tab === e.tabId) lastLook = null;   // P198
  if (e.frameId === 0) ctrlWordsTabsGone(e.tabId);   // P369: the Desk's tab loads another page (below)
  if (e.frameId === 0) deskKeysGone(e.tabId);        // 1 January 2027: the new document says key-taken again
  deskReloadCommitted(e);                            // 1 January 2027: our loading.html goes on to the Desk
  if (e.frameId !== 0 || !/^https?:/.test(e.url || '')) return;
  shown.delete(e.tabId);
  shown.add(e.tabId);
  if (shown.size > 500) shown.delete(shown.values().next().value);
});
// 28 December 2026: the Desk's page that asked for a popup over the Web window loads again or goes: the popup ends
// (thinclient-web-ctl closes its window and takes the layer away).
function overGone(tabId) {
  if (overTab === null || tabId !== overTab) return;
  overTab = null;
  if (!port) return;
  overWaiters.push(() => {});
  port.postMessage({type: 'over', on: false});
}
chrome.tabs.onRemoved.addListener((tabId) => { if (lastLook && lastLook.tab === tabId) lastLook = null; faultTabGone(tabId); supportGone(tabId); overGone(tabId); ctrlWordsTabsGone(tabId); deskKeysGone(tabId); deskReloadTabGone(tabId); shown.delete(tabId); backs.delete(tabId); leftAlone.delete(tabId); });

// The Desk's own window: the kiosk's first (its lowest id) ordinary or app window. Pop-ups (print view, sign-in) and
// later windows are windows the Desk opened.
function kioskWindow(all) {
  return all.filter((w) => w.type === 'normal' || w.type === 'app').sort((a, b) => a.id - b.id)[0] || null;
}
function deskTabOf(win) {
  const tabs = (win && win.tabs) || [];
  return tabs.find((t) => deskOrigin && (t.url || '').startsWith(deskOrigin)) || tabs[0] || null;
}

// P198: a message to desk-link.js in the Desk's page (top frame, the Desk's origin only); null when nobody answers.
const DESK_ANSWER_MS = 3000;   // above desk-link.js's own wait for the Desk (2 s)
function askDesk(tabId, msg, done) {
  let over = false;
  const finish = (answer) => { if (!over) { over = true; done(answer || null); } };
  setTimeout(() => finish(null), DESK_ANSWER_MS);
  chrome.tabs.sendMessage(tabId, Object.assign({origin: deskOrigin}, msg), {frameId: 0}, (answer) => {
    void chrome.runtime.lastError;
    finish(answer);
  });
}

// Close a tab the Desk opened: its window when it is the window's only tab. Never the Desk's own tab.
function closeOpened(win, tabId, deskWin) {
  const tabs = (win && win.tabs) || [];
  if (deskWin && win && win.id === deskWin.id) {
    const deskTab = deskTabOf(deskWin);
    if (tabs.length > 1 && tabs[0].id !== tabId && (!deskTab || deskTab.id !== tabId)) {
      chrome.tabs.remove(tabId, () => void chrome.runtime.lastError);
    }
    return;
  }
  if (win && tabs.length <= 1) chrome.windows.remove(win.id, () => void chrome.runtime.lastError);
  else chrome.tabs.remove(tabId, () => void chrome.runtime.lastError);
}

function tellDeskBlocked(deskWin, info) {
  const deskTab = deskTabOf(deskWin);
  if (!deskTab) { linkLog('blocked-window-closed'); return; }
  askDesk(deskTab.id, info ? {type: 'desk-blocked', info} : {type: 'desk-blocked'}, (answer) => {
    linkLog(answer && answer.told === true ? 'blocked-window-closed-desk-told' : 'blocked-window-closed');
  });
}

chrome.webNavigation.onErrorOccurred.addListener((e) => {
  if (e.frameId !== 0 || e.error !== BLOCKED) return;
  deskReady.then(() => chrome.windows.getAll({populate: true}, (all) => {
    if (chrome.runtime.lastError || !all) return;
    const deskWin = kioskWindow(all);
    const win = all.find((w) => (w.tabs || []).some((t) => t.id === e.tabId));
    const tab = win && win.tabs.find((t) => t.id === e.tabId);
    // In the Desk's own window only a later tab a page opened counts as opened from the Desk; its first tab is the Desk.
    const deskOwn = deskWin && win && win.id === deskWin.id &&
      (win.tabs[0].id === e.tabId || tab.openerTabId === undefined);
    if (!win || !deskWin || deskOwn) {
      // The Desk's own window (or one not known): to the Desk's address, as before.
      if (desk && withinThree(e.tabId)) chrome.tabs.update(e.tabId, {url: desk}, () => void chrome.runtime.lastError);
      return;
    }
    const close = () => { closeOpened(win, e.tabId, deskWin); tellDeskBlocked(deskWin); };
    if (!shown.has(e.tabId) || !withinThree(e.tabId)) { close(); return; }
    chrome.tabs.goBack(e.tabId, () => { if (chrome.runtime.lastError) close(); });
  }));
});

// P107 "Report error" (the server side's contract, section 24): when a page directly inside the Desk's page did not
// open, the Desk's page is told, so a person meets its "Report error" there too: {source: 'thinclient', type:
// 'frame-failed', origin, code, frame}, the address's origin only, never its path; frame: the name the Desk gave that
// frame (place-holder-...), or '' (contract section 24, 1 January 2027). NO_ANSWER: the frame's load failed
// (webNavigation); SERVER_ERROR: it was answered with 500 or above (frame-status.js, the document's own answer; a
// webRequest watch of every site would need a permission this extension does not take, P252). Only a frame whose
// parent is the top frame, in the Desk's own tab of the Desk's window. Not for a load that was stopped
// (net::ERR_ABORTED) or that the thin client itself refused (its own blocks). The same origin and code once in
// FRAME_QUIET for a tab and frame (its name, or its address). Without it nothing breaks: the Desk then shows what it shows today. The name: for
// SERVER_ERROR the frame's own window.name (frame-status.js); for NO_ANSWER no script of ours runs in the failed frame
// (Chromium's error page), so desk-support.js in the Desk's top frame looks for the one frame element whose address is
// the one that failed (address, never posted to the page); none or several: ''.
const FRAME_CODES = ['SERVER_ERROR', 'NO_ANSWER'];
// Not told: a stopped load, the thin client's own blocks, and an answer of 400 or above with an empty body (the server
// did answer, so it is no NO_ANSWER, and whether it was 500 or above is not known here).
const FRAME_NOT = ['net::ERR_ABORTED', BLOCKED, 'net::ERR_BLOCKED_BY_CLIENT', 'net::ERR_HTTP_RESPONSE_CODE_FAILURE'];
const FRAME_QUIET = 10000;
const frameTold = new Map();
function frameOrigin(url) {
  let u;
  try { u = new URL(url); } catch (e) { return ''; }
  return (u.protocol === 'https:' || u.protocol === 'http:') && u.origin !== 'null' ? u.origin : '';
}
const FRAME_NAME = /^place-holder-[A-Za-z0-9_-]{1,100}$/;   // as the Windows client (CONTRACT section 24)
function frameFailed(tabId, frameId, parentFrameId, url, code, name) {
  if (!Number.isInteger(tabId) || tabId < 0 || frameId === 0 || parentFrameId !== 0 || !FRAME_CODES.includes(code)) return;
  const origin = frameOrigin(url);
  if (!origin) return;
  const frame = typeof name === 'string' && FRAME_NAME.test(name) ? name : '';
  const address = frame ? '' : String(url).slice(0, 2048);   // for desk-support.js only, never for the page
  deskReady.then(() => {
    if (!deskOrigin) return;
    chrome.windows.getAll({populate: true}, (all) => {
      if (chrome.runtime.lastError || !all) return;
      const deskWin = kioskWindow(all);
      const tab = deskWin && (deskWin.tabs || []).find((t) => t.id === tabId);
      const url = tab && (tab.url || '');
      if (!tab || !(url === deskOrigin || url.startsWith(deskOrigin + '/'))) return;   // the Desk's window and page only
      const key = tabId + ' ' + origin + ' ' + code + ' ' + (frame || address);   // in memory only
      const now = Date.now();
      if (frameTold.has(key) && now - frameTold.get(key) < FRAME_QUIET) return;
      frameTold.delete(key);
      frameTold.set(key, now);
      if (frameTold.size > 200) frameTold.delete(frameTold.keys().next().value);
      const message = {type: 'frame-failed', origin, code, frame};
      chrome.tabs.sendMessage(tabId, {type: 'support-to-desk', origin: deskOrigin, message, address},
        {frameId: 0}, () => void chrome.runtime.lastError);
    });
  });
}
chrome.webNavigation.onErrorOccurred.addListener((e) => {
  if (e.frameId === 0 || e.parentFrameId !== 0 || FRAME_NOT.includes(e.error)) return;
  frameFailed(e.tabId, e.frameId, e.parentFrameId, e.url, 'NO_ANSWER');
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
    if (recent.length >= 3) {   // it keeps failing: it stays on its page, and the ERP hears of it (P198, fault reports)
      faultTell({what: 'sign_in', n: 400});
      return;
    }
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
    if (tabs.some((t) => deskTarget(t.pendingUrl || t.url) || blockedMark(t.pendingUrl || t.url))) return;   // P276, P198: below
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

// P198 (owner, 25 December 2026: links to our own pages open in the running Desk, without a reload): the path the Desk
// can open in place, or ''. A page of the business system ('/desk/...', '/insights...'), without its fragment; the
// Desk's own address ('/', '/place_holder' or the Desk's path) with its query and fragment, which name what to open
// (the Desk's team, 25 December 2026: the Desk then only comes to the front and opens what the address names).
function linkPath(url) {
  if (!deskOrigin || !url) return '';
  let u;
  let d;
  try { u = new URL(url); d = new URL(desk); } catch (e) { return ''; }
  if (u.origin !== deskOrigin) return '';
  let path = u.pathname + u.search;
  if (u.pathname === d.pathname || u.pathname === '/' || u.pathname === '/place_holder') path += u.hash;
  else if (!/^\/(desk\/|insights(?=[\/?]|$))/.test(path)) return '';
  return goodPath(path) ? path : '';
}
function goodPath(path) { return path.startsWith('/') && !path.startsWith('//') && !/[\s\\]/.test(path) && path.length <= 2000; }

// P198 (CONTRACT section 10, the Desk's team, 25 December 2026): a link to another of our own sites (Mail to a Drive
// file, Chat to the Drive) opens in the running Desk too: {site, path} for an https address whose host is one of
// ownHosts or under one (an address exactly), or null. site is the exact origin (a port only when the address has one).
function ownSite(url) {
  if (!deskOrigin || !url || !ownHosts.length) return null;
  let u;
  try { u = new URL(url); } catch (e) { return null; }
  if (u.protocol !== 'https:' || u.origin === deskOrigin || u.username || u.password) return null;
  const h = u.hostname.toLowerCase();
  const ip = /^[0-9.]+$/.test(h);
  if (!ownHosts.some((d) => h === d || (!ip && h.endsWith('.' + d)))) return null;
  const path = u.pathname + u.search + u.hash;
  return goodPath(path) ? {site: u.origin, path} : null;
}

// P198: the Web window's way to tell the Desk that a page was not allowed. The Web extension hands this path of the
// Desk's own site over as it hands over any address of the Desk (the strip's title, thinclient-web-ctl, a second
// kiosk browser process); here it is never loaded: its window closes and the Desk is told, as for a window of its own.
// P374 (owner, 26 December 2026; CONTRACT section 16): the Web window's messages come the same way, in the mark's
// fragment (never sent to the Desk's server): {type: 'blocked', host}, {type: 'upload-off', site},
// {type: 'download-off', site}, {type: 'uploaded', site, name, size} or {type: 'download', site, name, size}. Anything
// else in it is dropped; the mark alone
// is the plain "blocked" of before. A "blocked" marked extra (a refused page the Desk was not told of before P374)
// reaches only a Desk that announced the new types (desk-link.js).
const BLOCKED_PATH = '/.thinclient/blocked';
function blockedMark(url) {
  if (!deskOrigin || typeof url !== 'string') return false;
  return url === deskOrigin + BLOCKED_PATH || url.startsWith(deskOrigin + BLOCKED_PATH + '#');
}
const WEB_HOST = /^[a-z0-9.-]{1,253}$/;
const WEB_SITE = /^[a-z][a-z0-9-]{0,31}$/;
function blockedInfo(url) {
  const at = url.indexOf('#');
  if (at < 0) return null;
  let q;
  try { q = new URLSearchParams(url.slice(at + 1)); } catch (e) { return null; }
  const type = q.get('type'), host = q.get('host') || '', site = q.get('site') || '';
  if (type === 'blocked') {
    if (!WEB_HOST.test(host) || !host.includes('.')) return null;
    return q.get('extra') === '1' ? {type, host, extra: true} : {type, host};   // extra: see desk-link.js
  }
  if (type === 'upload-off' || type === 'download-off') return WEB_SITE.test(site) ? {type, site} : null;
  if (type === 'uploaded' || type === 'download') {
    const name = q.get('name') || '', size = q.get('size') || '';
    if (!WEB_SITE.test(site) || !name || name.length > 255 || /[\u0000-\u001f\u007f\\/]/.test(name) ||
        !/^[0-9]{1,15}$/.test(size)) return null;
    return {type, site, name, size: Number(size)};
  }
  return null;
}

const moving = new Set();
const leftAlone = new Set();   // P198: tabs on another of our sites the Desk did not answer for: their window stays
function toDesk(tab, url) {
  if (blockedMark(url)) { handedBlocked(tab, blockedInfo(url)); return; }
  const target = deskTarget(url);
  const other = target ? null : ownSite(url);
  if ((!target && !other) || moving.has(tab.id) || (other && leftAlone.has(tab.id))) return;
  chrome.windows.getAll({populate: true}, (all) => {
    if (chrome.runtime.lastError || !all) return;
    // The Desk's own window: the kiosk's first (its lowest id), which shows the Desk.
    const deskWin = all.filter((w) => (w.tabs || []).some((t) => (t.url || '').startsWith(deskOrigin)))
      .sort((a, b) => a.id - b.id)[0];
    const win = all.find((w) => w.id === tab.windowId);
    if (!deskWin || !win || deskWin.id === win.id || win.type !== 'normal') return;
    const deskTab = deskWin.tabs.find((t) => (t.url || '').startsWith(deskOrigin)) || deskWin.tabs[0];
    moving.add(tab.id);
    // The extra window closes as before, whichever way the address reached the Desk.
    const done = (event) => {
      if ((win.tabs || []).length <= 1) chrome.windows.remove(win.id, () => void chrome.runtime.lastError);
      else chrome.tabs.remove(tab.id, () => void chrome.runtime.lastError);
      setTimeout(() => moving.delete(tab.id), 10000);
      linkLog(event);
    };
    const reload = () => chrome.tabs.update(deskTab.id, {url: target}, () => {
      void chrome.runtime.lastError;
      done('desk-link-moved-into-the-desk');
    });
    if (other) {
      // ok: shown in the Desk; an answered ok:false: no app of this person shows it, so the window closes and the
      // Desk is not reloaded; no answer within the wait, or no "open-link": as before, the window stays.
      askDesk(deskTab.id, {type: 'desk-open-link', site: other.site, path: other.path}, (answer) => {
        if (answer && answer.ok === true) { done('site-link-opened-in-the-desk'); return; }
        if (answer && answer.answered === true) { done('site-link-not-shown-closed'); return; }
        leftAlone.add(tab.id);
        moving.delete(tab.id);
        // meanwhile the window may have gone on to an address of the Desk (a site's own redirect): that still moves
        chrome.tabs.get(tab.id, (now) => {
          if (chrome.runtime.lastError || !now) return;
          const at = now.pendingUrl || now.url;
          if (deskTarget(at)) toDesk(now, at);
        });
      });
      return;
    }
    const path = linkPath(url);
    if (!path) { reload(); return; }
    // The Desk opens it in place when it announced "open-link" and answers ok; otherwise the old way (a reload).
    askDesk(deskTab.id, {type: 'desk-open-link', path}, (answer) => {
      if (answer && answer.ok === true) done('desk-link-opened-in-the-desk');
      else reload();
    });
  });
}

function handedBlocked(tab, info) {
  if (moving.has(tab.id)) return;
  moving.add(tab.id);
  chrome.windows.getAll({populate: true}, (all) => {
    setTimeout(() => moving.delete(tab.id), 10000);
    if (chrome.runtime.lastError || !all) return;
    const deskWin = kioskWindow(all);
    const win = all.find((w) => w.id === tab.windowId);
    if (win) closeOpened(win, tab.id, deskWin);
    if (deskWin) tellDeskBlocked(deskWin, info);
  });
}
chrome.tabs.onCreated.addListener((tab) => deskReady.then(() => toDesk(tab, tab.pendingUrl || tab.url)));
chrome.tabs.onUpdated.addListener((tabId, change, tab) => {
  if (change.url) deskReady.then(() => toDesk(tab, change.url));
});

// The Desk's keys over the windows (P198, the owner's points of 28 December 2026; the Windows client's CONTRACT lines 1
// and 2 of that day). After Ctrl+` or Ctrl+Tab (ctrl-words.js in any frame of any page here, or Ctrl+` in the Web window,
// which thinclient-web-ctl tells the helper: "app-next"), the Desk's own page gets "ctrl-up" once, when Ctrl is let go,
// whatever page has the keyboard; meanwhile, while the Desk said it takes them ("keys-1228" in its hello's can,
// desk-link.js tells us), the words for the arrows, Enter and Esc with Ctrl held. Every frame is told when it is armed
// and when not (ctrl-words.js takes the keys only then). Armed for CTRL_WORDS_ARMED_MS at most: a release nobody saw
// (the keyboard between two windows) leaves nothing taken for long; the Desk's own fallback switches by itself.
// P369 steps 3-5 (the Desk's tabs; agreed with the Desk side for this build, 28 December 2026): while the Desk's hello
// names "tab-keys-1228", Ctrl+Tab and Ctrl+Shift+Tab in its own tab (any frame) come here from ctrl-words.js instead of
// reaching the page, and the Desk gets "tab-next" / "tab-previous" (then the release and the words as above). Only the
// tab whose top frame said so (tabsTab); it is forgotten when that tab loads another page or closes, so a sign-in page
// or a Desk page from before keeps its Ctrl+Tab.
const CTRL_WORDS_ARMED_MS = 10000;
const DESK_KEY_WORDS = ['left', 'right', 'up', 'down', 'enter', 'cancel'];
const ctrlWords = {armed: false, words: false, timer: 0, tabsTab: null};
function ctrlWordsTell() {
  const msg = (t) => Object.assign({type: 'ctrl-words-armed', on: ctrlWords.armed, words: ctrlWords.words,
                                    tabs: t.id === ctrlWords.tabsTab}, deskKeys.taken && t.id === deskKeys.tab ? {taken: true} : {});
  chrome.tabs.query({}, (tabs) => (tabs || []).forEach((t) => chrome.tabs.sendMessage(t.id, msg(t), () => void chrome.runtime.lastError)));
}
// The tab that took the tab keys loads another page or closes (the listeners above, onCommitted and onRemoved).
function ctrlWordsTabsGone(tabId) {
  if (ctrlWords.tabsTab === null || tabId !== ctrlWords.tabsTab) return;
  ctrlWords.tabsTab = null;
  ctrlWordsTell();
}
function ctrlWordsArm(on) {
  clearTimeout(ctrlWords.timer);
  ctrlWords.armed = on;
  if (on) ctrlWords.timer = setTimeout(() => ctrlWordsArm(false), CTRL_WORDS_ARMED_MS);
  ctrlWordsTell();
}
// The worker starts (the browser's start, or Chromium restarting it): it knows no Desk tab that takes Ctrl+Tab, so every
// page is told to leave the key alone (a page that still took it would make Ctrl+Tab dead), and the Desk's own page is
// asked for its hello again (desk-link.js), which tells us anew (review of 28 December 2026).
ctrlWordsTell();
deskReady.then(() => {
  if (!deskOrigin) return;
  chrome.tabs.query({}, (tabs) => (tabs || []).forEach((t) => {
    if (!(t.url || '').startsWith(deskOrigin + '/') && t.url !== deskOrigin) return;
    chrome.tabs.sendMessage(t.id, {type: 'desk-hello-again', origin: deskOrigin}, {frameId: 0},
                            () => void chrome.runtime.lastError);
  }));
});
// To the Desk's own page (its top frame); desk-link.js posts it to the page as {source: 'thinclient', type: 'key', key}
// (1 January 2027: with its id and front, when `extra` has them).
function deskKeyToDesk(key, extra) {
  deskReady.then(() => {
    if (!deskOrigin) return;
    chrome.tabs.query({}, (tabs) => (tabs || []).forEach((t) => {
      if (!(t.url || '').startsWith(deskOrigin + '/') && t.url !== deskOrigin) return;
      chrome.tabs.sendMessage(t.id, Object.assign({type: 'desk-key', origin: deskOrigin, key}, extra || {}), {frameId: 0},
                              () => void chrome.runtime.lastError);
    }));
  });
}
function deskKeyUp() {
  if (!ctrlWords.armed) return;
  ctrlWordsArm(false);
  deskKeyToDesk('ctrl-up');
}
function deskKeyFromWeb(key, id, front) {
  const withId = (key === 'app-next' || key === 'app-previous') && typeof id === 'string' && DESK_ID.test(id) &&
    DESK_FRONTS.includes(front);
  if (withId) {
    // 1 January 2027 (CONTRACT section 9): taken by sway (front "desk") or in the Web window ("browser"), with an id
    ctrlWordsArm(true);
    deskKeyToDesk(key, {id, front});
    // Ctrl let go in the Desk's window before this press came round (the frames saw it first): ctrl-up at once, after
    // it; that release counts once, and only when it is recent (not one from before, say after Ctrl+C)
    if (front === 'desk' && deskKeys.ctrlUp > deskKeys.ctrlDown && Date.now() - deskKeys.upAt <= DESK_UP_MS) {
      deskKeys.ctrlUp = 0;
      deskKeyUp();
    }
  } else if (key === 'app-next') { ctrlWordsArm(true); deskKeyToDesk('app-next'); }
  else if (key === 'commands' || key === 'home') deskKeyToDesk(key);   // Alt+Space, Alt+Home in the Web window
  else if (key === 'ctrl-up') deskKeyUp();
}

// A Desk that does not answer (owner, 1 January 2027: "yes, show the frozen-Desk box after 6 seconds"; tcfrozen.py;
// CONTRACT section 9). While the Desk's own page (its top frame, in its tab) names "key-taken" in its hello, the helper
// and so thinclient-web-ctl are told ({type: 'desk-keys', taken, support}); sway then takes Ctrl+` in the Desk's window
// and the keys come back here with an id. Forgotten at each new document in that tab and when it closes; not on the
// Desk's own sign-in page. "support": a Get help question or view is on (no box then). The Desk's answer, key-taken
// {id}, goes to the helper as it comes. ctrl-up after a key taken by sway: the frames of the Desk's tab tell when Ctrl
// goes down and up (ctrl-words.js, only while "taken"), so a release that came before the press's round trip still gives
// ctrl-up once, after it.
// "Load again" (deskReload) loads only the Desk again, in its own tab: no new tab, no tab closed (the Desk's window may
// be an app window, which takes no second tab: review of 922bf69e9). The tab goes first to our own page
// (loading.html, allowed by the kiosk's policy), which has a page process of its own, and once that page has committed
// the Desk's start address loads there. Chromium runs the old page's "beforeunload" first; a page that stands still
// does not answer it, and Chromium goes on after its own short time. A page that woke meanwhile may ask "Leave site?":
// the person decides (box-main.js marks it); after "Stay" the Desk stays and nothing more is asked. Nothing else is
// touched: a print view or popup the Desk opened stays. One small case: such a popup of the Desk's own site shares its
// page process, which then stays as it was. When it does not work (no Desk tab, our page refused or not there within
// DESK_RELOAD_MAX_MS, the Desk's address refused), the helper is told ({type: 'desk-reload-failed'}), and the thin
// client writes it to its journal and shows its box again.
// Our page never stays: whenever it comes in a tab's top frame, the Desk's start address loads there, whether a press
// is remembered or not (it came late, after "Leave site?" answered after the time; the person went back to it in the
// tab's history; this worker started anew meanwhile), and when this worker starts, in every tab already on it. No page
// can open it (no web_accessible_resources): only this extension sends a tab there (review of 17334ea84).
function deskKeysTell(always) {
  // only while the Desk answers key-taken, or when that ends: nothing new for a Desk that does not name it; `always`
  // (the helper connected): what is known now, also "not taken", so nothing of an earlier worker stays on
  const now = {taken: deskKeys.taken, support: supportBusy()};
  const before = deskKeys.told;
  if (!port) return;
  if (always === true) { deskKeys.told = now; port.postMessage(Object.assign({type: 'desk-keys'}, now)); return; }
  if (!now.taken && !(before && before.taken)) { deskKeys.told = now; return; }
  if (before && before.taken === now.taken && before.support === now.support) return;
  deskKeys.told = now;
  port.postMessage(Object.assign({type: 'desk-keys'}, now));
}
function deskSignIn(url) {
  try { return /^\/login(\/|$)/.test(new URL(url).pathname); } catch (e) { return true; }
}
function deskTaken(tabId, taken, url) {
  chrome.tabs.get(tabId, (tab) => {
    if (chrome.runtime.lastError || !tab) return;
    // the hello's address and the tab's present one (a hello just before the move to the sign-in page)
    const signIn = deskSignIn(url) || (typeof tab.url === 'string' && tab.url !== '' && deskSignIn(tab.url));
    chrome.windows.getAll({}, (all) => {
      const win = kioskWindow(all || []);
      const own = !!win && win.id === tab.windowId;   // the Desk's own window, never a window it opened
      if (!own) return;
      deskKeys.tab = tabId;
      deskKeys.taken = taken && !signIn;
      deskKeysTell();
      ctrlWordsTell();
    });
  });
}
function deskKeysGone(tabId) {
  if (deskKeys.tab === null || tabId !== deskKeys.tab) return;
  deskKeys.tab = null;
  if (!deskKeys.taken) return;
  deskKeys.taken = false;
  deskKeysTell();
  ctrlWordsTell();
}
function deskCtrlEdge(down) {
  deskKeys.edges += 1;
  if (down) deskKeys.ctrlDown = deskKeys.edges;
  else { deskKeys.ctrlUp = deskKeys.edges; deskKeys.upAt = Date.now(); }
}
function deskReloadFailed() {
  if (port) port.postMessage({type: 'desk-reload-failed'});
}
function deskReload() {
  const page = chrome.runtime.getURL('loading.html');
  deskReady.then(() => chrome.windows.getAll({populate: true}, (all) => {
    if (chrome.runtime.lastError) { deskReloadFailed(); return; }
    const win = kioskWindow(all || []);
    const tab = win && ((win.tabs || []).find((t) => t.id === deskKeys.tab) || deskTabOf(win));
    if (!tab) { deskReloadFailed(); return; }
    if (deskReloads.has(tab.id)) return;              // on its way already
    const entry = {timer: null, asked: false};
    entry.timer = setTimeout(() => {
      if (deskReloads.get(tab.id) !== entry) return;
      deskReloads.delete(tab.id);
      if (!entry.asked) deskReloadFailed();            // after "Leave site?" the person decided
    }, DESK_RELOAD_MAX_MS);
    deskReloads.set(tab.id, entry);
    chrome.tabs.update(tab.id, {url: page}, () => {
      if (!chrome.runtime.lastError) return;
      clearTimeout(entry.timer);
      deskReloads.delete(tab.id);
      deskReloadFailed();
    });
  }));
}
function deskReloadCommitted(e) {
  if (e.frameId !== 0 || !(e.url || '').startsWith(chrome.runtime.getURL('loading.html'))) return;
  const entry = deskReloads.get(e.tabId);
  if (entry) { clearTimeout(entry.timer); deskReloads.delete(e.tabId); }
  deskReloadDesk(e.tabId);
}
function deskReloadDesk(tabId) {
  deskReady.then(() => chrome.tabs.update(tabId, {url: desk || deskOrigin + '/'}, () => {
    if (chrome.runtime.lastError) deskReloadFailed();
  }));
}
// this worker starts: a tab left on our page (the worker ended before it arrived) goes on to the Desk
deskReady.then(() => chrome.tabs.query({}, (tabs) => (tabs || []).forEach((t) => {
  if ((t.url || '').startsWith(chrome.runtime.getURL('loading.html'))) deskReloadDesk(t.id);
})));
function deskReloadAsked(tabId) {
  const entry = deskReloads.get(tabId);
  if (entry) entry.asked = true;
}
// (called from the one commit listener and the one closed-tab listener above)
function deskReloadTabGone(tabId) {
  const entry = deskReloads.get(tabId);
  if (entry) { clearTimeout(entry.timer); deskReloads.delete(tabId); }
}
// 28 December 2026 (CONTRACT section 9, "Between the key and the box"): the letters typed in the Web window after
// Alt+Space before the Desk's box had the keyboard, to the Desk's own page (its top frame), for its command box;
// desk-link.js posts them as {source: 'thinclient', type: 'typed', text}. 0 to TYPED_MAX characters without control
// characters ('' when none: one for each Alt+Space); never logged.
const TYPED_MAX = 100;
function typedOk(text) {
  return typeof text === 'string' && text.length <= TYPED_MAX &&
    !/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/.test(text);
}
function deskTypedFromWeb(text) {
  if (!typedOk(text)) return;
  deskReady.then(() => {
    if (!deskOrigin) return;
    chrome.tabs.query({}, (tabs) => (tabs || []).forEach((t) => {
      if (!(t.url || '').startsWith(deskOrigin + '/') && t.url !== deskOrigin) return;
      chrome.tabs.sendMessage(t.id, {type: 'desk-typed', origin: deskOrigin, text}, {frameId: 0},
                              () => void chrome.runtime.lastError);
    }));
  });
}
// The frames' and the Desk's messages for it (from the one message listener above, which hands them here). True when
// the message was one of these.
function ctrlWordsMessage(msg, sender, reply) {
  if (msg.type === 'ctrl-words') {
    const own = !!sender.tab && ctrlWords.tabsTab !== null && sender.tab.id === ctrlWords.tabsTab;
    if (msg.what === 'hello') {
      const taken = deskKeys.taken && !!sender.tab && sender.tab.id === deskKeys.tab;
      reply(Object.assign({on: ctrlWords.armed, words: ctrlWords.words, tabs: own}, taken ? {taken} : {}));
    }
    else if (msg.what === 'press') ctrlWordsArm(true);
    else if (msg.what === 'tab' && own) { ctrlWordsArm(true); deskKeyToDesk(msg.back === true ? 'tab-previous' : 'tab-next'); }
    else if (msg.what === 'up') deskKeyUp();
    else if (msg.what === 'ctrl' && sender.tab && sender.tab.id === deskKeys.tab && deskKeys.taken) {
      deskCtrlEdge(msg.down === true);   // 1 January 2027: Ctrl down or up in the Desk's tab (above)
      if (msg.down !== true) deskKeyUp();
    }
    else if (msg.what === 'word' && ctrlWords.armed && ctrlWords.words && DESK_KEY_WORDS.includes(msg.word)) deskKeyToDesk(msg.word);
    return true;
  }
  if (msg.type === 'desk-can') {
    // desk-link.js, from the Desk's own page and its top frame only (the same check as the token's)
    let origin = sender.origin || '';
    try { origin = origin || new URL(sender.url).origin; } catch (e) { origin = ''; }
    deskReady.then(() => {
      if (!deskOrigin || origin !== deskOrigin || sender.frameId !== 0) return;
      ctrlWords.words = msg.words === true;
      if (msg.tabs === true) ctrlWords.tabsTab = sender.tab.id;
      else if (ctrlWords.tabsTab === sender.tab.id) ctrlWords.tabsTab = null;
      ctrlWordsTell();
    });
    return true;
  }
  return false;
}

// P198 fault reports (owner, 28 December 2026: "build a feature for tc and wc to send logs automatically when something
// unusual happens"; docs/guides/fault-logs.md, the thin client's section). As the Windows client's main process does
// (faults.js, Hangs), the page in front of the Desk's browser is watched: the top frame and the editor's frame (its own
// process). One heartbeat (review of b1ed33b01): the questions are the net's (netRound above, every frame every 2
// seconds, one question out per frame, alive.js answering); nothing here asks a page.
// - "hung" (faultHung, in the net's round): a top frame or editor that answered before, whose question has been out
//   for 15 seconds while in sight (its last answer said it was not hidden) and with no message box or print window
//   open in its tab, counted from when the last box or print window closed (a box stops its page, and that is no
//   hang); once for the spell, "back" when it answers. A frame that never answered is not counted (as the net).
// - "crashed" (faultRound, every 5 seconds, the active tab of the window in front): a document that answered and then
//   is gone, or refuses (the net drops it), twice in a row, without a new page in its frame.
// Every faultRound also beats, so thinclient-faults sees when this browser itself stands still. Only a word and a part
// go to the helper (tcfaults.from_kiosk), never an address or a title.
const FAULT_EVERY = 5000, FAULT_HUNG = 15000;
const faultDocs = new Map();   // documentId -> what the crash watch knows of it
let faultTicked = -Infinity;
function faultTell(word) { if (port) port.postMessage(Object.assign({type: 'fault'}, word)); }
function faultPart(url, frameId) {
  let u = null;
  try { u = new URL(url); } catch (e) { return 'desk'; }
  if (frameId && /\/web-apps\/apps\//.test(u.pathname)) return 'editor';
  if (/^\/if\/flow\//.test(u.pathname)) return 'sign_in';
  if (u.hostname === '127.0.0.1' || u.hostname === 'localhost') return 'start';
  return 'desk';
}
const faultPrints = new Set();   // the lines of frames with a print window open (box.js)
function faultPrintLine(line) {
  line.onMessage.addListener((msg) => {
    if (msg && msg.open === true) faultPrints.add(line);
    else if (msg && msg.open === false) faultPrints.delete(line);
  });
  line.onDisconnect.addListener(() => { faultPrints.delete(line); });
}
function faultBoxTabs() {     // the tabs with a message box or a print window open: their pages stand still for it
  const tabs = new Set();
  for (const line of boxFrames.keys()) if (line.sender && line.sender.tab) tabs.add(line.sender.tab.id);
  for (const line of faultPrints) if (line.sender && line.sender.tab) tabs.add(line.sender.tab.id);
  return tabs;
}
function faultMoved(tabId, frameId) {
  for (const doc of faultDocs.values()) {
    if (doc.tabId === tabId && (frameId === 0 || doc.frameId === frameId)) doc.moved = true;
  }
}
function faultMissed(doc) {
  if (!doc.answered || doc.moved || doc.crashed) return;
  doc.misses += 1;
  if (doc.misses >= 2) {
    doc.crashed = true;
    faultTell({what: 'crashed', part: doc.part});
  }
}
// A page on its way out is no crash (Chromium always has onBeforeNavigate; the tests' small fakes may not).
if (chrome.webNavigation.onBeforeNavigate) chrome.webNavigation.onBeforeNavigate.addListener((d) => faultMoved(d.tabId, d.frameId));
// A new page committed, and a tab closed: told from the listeners above (one each, as the tests' fakes keep one).
function faultTabGone(tabId) {
  for (const [id, doc] of faultDocs) if (doc.tabId === tabId) faultDocs.delete(id);
}
function faultHung(now) {
  const boxed = faultBoxTabs();
  for (const doc of netDocs.values()) {
    if (doc.frameId !== 0 && doc.part !== 'editor') continue;
    if (boxed.has(doc.tabId)) doc.calm = now;
    if (doc.hung || !doc.answered || doc.since === null || doc.hidden) continue;
    const from = doc.calm === null ? doc.since : Math.max(doc.since, doc.calm);
    if (now - from >= FAULT_HUNG) {
      doc.hung = true;
      faultTell({what: 'hung', part: doc.part});
    }
  }
}
async function faultRound() {
  const now = performance.now();
  if (now - faultTicked < FAULT_EVERY - 1000) return;
  faultTicked = now;
  faultTell({what: 'beat'});
  let tab = null;
  try {
    const win = await chrome.windows.getLastFocused({populate: true});
    if (win && win.state !== 'minimized') tab = (win.tabs || []).find((t) => t.active) || null;
  } catch (e) { tab = null; }
  let frames = [];
  if (tab) {
    try { frames = (await chrome.webNavigation.getAllFrames({tabId: tab.id})) || []; } catch (e) { frames = []; }
  }
  const chosen = frames.filter((f) => f.documentId && (f.frameId === 0 || /\/web-apps\/apps\//.test(f.url || '')));
  const ids = new Set(chosen.map((f) => f.documentId));
  const alive = (id) => { const net = netDocs.get(id); return !!(net && net.answered); };
  for (const [id, doc] of faultDocs) {
    if (ids.has(id) && alive(id)) continue;
    if (!tab || doc.tabId !== tab.id || doc.moved || !doc.answered || doc.crashed) { faultDocs.delete(id); continue; }
    faultMissed(doc);   // its tab is in front, it is gone or refuses, and no new page came into its frame
  }
  for (const f of chosen) {
    let doc = faultDocs.get(f.documentId);
    if (!doc) {
      doc = {tabId: tab.id, frameId: f.frameId, part: faultPart(f.url, f.frameId), answered: false, misses: 0,
             moved: false, crashed: false};
      faultDocs.set(f.documentId, doc);
    }
    if (alive(f.documentId)) {
      doc.answered = true;
      doc.misses = 0;
    }
  }
}
setInterval(() => { faultRound().catch(() => {}); }, FAULT_EVERY);
// P198 (29 December 2026): the last copy without a connection, the same as the Windows client's (offline.js).
if (typeof importScripts === 'function') importScripts('offline.js');
