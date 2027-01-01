// "Get help" (owner, 26 December 2026; CONTRACT section 17, "Channels"): the road between the Desk's page and the support
// gate. The page cannot open consent.sock; it posts to its own window and this script, in the top frame only, passes the
// message to the background, which passes it to the native helper and so to the gate. The way back is the same.
//
//   the Desk posts  {source: 'desk', type: 'support-open', view}                 a helper took the person's request
//                   {source: 'desk', type: 'cover', seq, all, boxes}            what the picture must hide
//                   {source: 'desk', type: 'support-close'}
//   this script     {source: 'thinclient', type: 'cover-ok', seq}               no picture without these boxes leaves now
//   posts back      {source: 'thinclient', type: 'support-state', state, helper}
//                   {source: 'thinclient', type: 'support-ended', reason}
//
// A message counts only when the page posted it to itself (event.source and event.origin), in the top frame, and only
// in the shape below (seq a whole number, at most 32 boxes of four numbers); anything else is dropped here, and the
// background checks again that it came from the Desk's own address (desk.json) and its top frame. The question, the
// strip and their buttons are content.js's, never the page's.
//
// "Report error" (P107; owner, 29 and 30 December 2026, "build" 1 January 2027; docs/guides/thin-clients.md) goes the same
// road, to thinclient-faults through the native helper instead of the gate:
//
//   the Desk posts  {source: 'desk', type: 'report', id, kind, page, code, message, all, boxes, message_box, labels}
//   this script     {source: 'thinclient', type: 'report-taken', id}               the picture is taken
//   posts back      {source: 'thinclient', type: 'report-state', id, state, case}  sent (with case), waiting or failed
//   and             {source: 'thinclient', type: 'frame-failed', origin, code, frame}   a page directly inside this
//                   one did not open (contract section 24): its origin only; code SERVER_ERROR or NO_ANSWER; frame the
//                   name the Desk gave that frame (place-holder-...), or '' when it is not known. For NO_ANSWER the
//                   background knows no name (no script of ours runs in Chromium's error page): this script takes the
//                   name of the one frame element of this page whose address is the one that failed (the background
//                   gives that address to this script only, never to the page); none, or several: ''.
//
// After the Desk's page has loaded (its first {source: 'desk', type: 'hello'} in this document, contract section 24,
// 1 January 2027), this script asks the background once ({type: 'report-back'}), and the thin client posts a
// report-state for each report of the person signed in whose end no Desk heard yet (waiting, sent with its case,
// failed). An end counts as heard when this script posted it to a page that said its hello: it answers the background
// {posted: true} then, and the thin client keeps that end no longer; until then it is told again after the next load.
//
// Its shape: everything grey unless `all` is exactly false and there are at most 32 boxes of four numbers (else all
// grey, never refused); at most 32 labels {text (1 to 40 characters), box}, else none; message_box four numbers or
// none. The thin client checks it all again, and whether a label may be drawn. This script puts its own `at` on it
// (Date.now() when the Desk's message arrives here, never a value from the page): the thin client takes no picture of
// a press that took too long to reach it, because the Desk paints again 2 seconds after the press.
//
// When the page goes away (a full load, a reload, sign-out, the tab closing) after it handed a view over, this script
// sends support-close itself (pagehide), so the gate covers everything and ends the view before the next page shows;
// the page may not have said so (a crash, a reload). The background does the same when the tab's top frame commits a
// new document or the tab closes. Written with AI assistance (Claude).
(() => {
  if (window.top !== window) return;
  const MAX_BOXES = 32;         // CONTRACT section 17
  const MAX_COORD = 100000;     // pixels; far beyond any screen, so a stray number cannot overflow the gate
  const VIEW = /^[0-9a-f]{32}$/;   // the Help Request's id: 32 lower-case hex (CONTRACT section 17, exact forms)
  const WORD = /^[a-z][a-z0-9_]{0,31}$/;
  const REPORT_KINDS = ['page_not_open', 'sign_in_failed', 'start_failed', 'other'];   // P107
  const REPORT_STATES = ['sent', 'waiting', 'failed'];
  const FRAME_CODES = ['SERVER_ERROR', 'NO_ANSWER'];   // P107, contract section 24
  const FRAME_ORIGIN = /^https?:\/\/[a-z0-9.-]{1,253}(:[0-9]{1,5})?$/;
  const FRAME_NAME = /^place-holder-[A-Za-z0-9_-]{1,100}$/;   // as the Windows client (CONTRACT section 24)

  const num = (n) => typeof n === 'number' && Number.isFinite(n) && Math.abs(n) <= MAX_COORD;
  const seqOk = (n) => Number.isSafeInteger(n) && n >= 0;

  // P107: the Desk's "Report error", rebuilt with only its own fields, or null (no id, a kind not known).
  function reportShape(d) {
    if (typeof d.id !== 'string' || !VIEW.test(d.id) || !REPORT_KINDS.includes(d.kind)) return null;
    const box = (b) => Array.isArray(b) && b.length === 4 && b.every(num) && b[2] >= 0 && b[3] >= 0 ? [b[0], b[1], b[2], b[3]] : null;
    const out = {type: 'report', id: d.id, kind: d.kind, page: typeof d.page === 'string' ? d.page.slice(0, 60) : 'unknown',
                 all: true, boxes: [], labels: [], message_box: null};
    if (typeof d.code === 'string') out.code = d.code.slice(0, 40);
    if (typeof d.message === 'string') out.message = d.message.slice(0, 300);
    if (d.all === false && Array.isArray(d.boxes) && d.boxes.length <= MAX_BOXES) {
      const boxes = d.boxes.map(box);
      if (boxes.every(Boolean)) { out.all = false; out.boxes = boxes; }
    }
    if (Array.isArray(d.labels) && d.labels.length <= MAX_BOXES) {
      out.labels = d.labels.filter((l) => l && typeof l === 'object' && typeof l.text === 'string' && l.text.length >= 1 &&
        l.text.length <= 40 && box(l.box)).map((l) => ({text: l.text, box: box(l.box)}));
    }
    if (d.message_box !== undefined && d.message_box !== null) out.message_box = box(d.message_box);
    // the names the Desk knows (contract version 4): for cleaning only (the log, the error sentence), never kept or sent
    if (Array.isArray(d.names)) out.names = d.names.slice(0, 200).filter((n) => typeof n === 'string' && n.length >= 1 && n.length <= 80);
    out.at = Date.now();   // when the press reached this script: ours, never the page's `at`
    return out;
  }

  // The Desk's message, checked and rebuilt with only its own fields, or null.
  function fromDesk(d) {
    if (d.type === 'report') return reportShape(d);
    if (d.type === 'support-open') return typeof d.view === 'string' && VIEW.test(d.view) ? {type: 'support-open', view: d.view} : null;
    if (d.type === 'support-close') return {type: 'support-close'};
    if (d.type !== 'cover' || !seqOk(d.seq) || typeof d.all !== 'boolean') return null;
    if (d.all) return {type: 'cover', seq: d.seq, all: true, boxes: []};
    if (!Array.isArray(d.boxes) || d.boxes.length > MAX_BOXES) return null;
    const boxes = [];
    for (const b of d.boxes) {
      if (!Array.isArray(b) || b.length !== 4 || !b.every(num) || b[2] < 0 || b[3] < 0) return null;
      boxes.push([b[0], b[1], b[2], b[3]]);
    }
    return {type: 'cover', seq: d.seq, all: false, boxes};
  }

  // P107: the name of the one frame element of this page whose address is the one that failed, or ''.
  const bare = (a) => { try { const u = new URL(a); u.hash = ''; return u.href; } catch (e) { return ''; } };
  function frameAt(address) {
    const want = typeof address === 'string' && address ? bare(address) : '';
    if (!want) return '';
    const names = new Set();
    try {
      for (const f of document.querySelectorAll('iframe')) if (bare(f.src) === want) names.add(f.name);
    } catch (e) { return ''; }
    const [name] = names;
    return names.size === 1 && typeof name === 'string' && FRAME_NAME.test(name) ? name : '';
  }

  // The gate's message for the page, checked and rebuilt, or null.
  function toDesk(m, address) {
    if (m.type === 'cover-ok') return seqOk(m.seq) ? {type: 'cover-ok', seq: m.seq} : null;
    if (m.type === 'support-state') {
      if (typeof m.state !== 'string' || !WORD.test(m.state)) return null;
      return {type: 'support-state', state: m.state, helper: typeof m.helper === 'string' ? m.helper.slice(0, 140) : ''};
    }
    if (m.type === 'report-taken') return typeof m.id === 'string' && VIEW.test(m.id) ? {type: 'report-taken', id: m.id} : null;
    if (m.type === 'report-state') {
      if (typeof m.id !== 'string' || !VIEW.test(m.id) || !REPORT_STATES.includes(m.state)) return null;
      return {type: 'report-state', id: m.id, state: m.state, case: typeof m.case === 'string' ? m.case.slice(0, 32) : ''};
    }
    if (m.type === 'frame-failed') {   // P107, contract section 24: the origin only, never a path
      if (typeof m.origin !== 'string' || !FRAME_ORIGIN.test(m.origin) || !FRAME_CODES.includes(m.code)) return null;
      const frame = typeof m.frame === 'string' && FRAME_NAME.test(m.frame) ? m.frame : frameAt(address);
      return {type: 'frame-failed', origin: m.origin, code: m.code, frame};
    }
    if (m.type === 'support-ended') return typeof m.reason === 'string' && WORD.test(m.reason) ? {type: 'support-ended', reason: m.reason} : null;
    return null;
  }

  let open = false;   // this page handed a view over and has not closed it
  let hello = false;  // P107: the Desk's page said its hello in this document (its own script runs and listens)
  window.addEventListener('message', (e) => {
    const d = e.data;
    if (e.source !== window || e.origin !== location.origin || !d || typeof d !== 'object' || d.source !== 'desk') return;
    if (d.type === 'hello') {   // the Desk has loaded: once in this document, its reports' states (contract section 24)
      if (!hello) chrome.runtime.sendMessage({type: 'report-back'}, () => void chrome.runtime.lastError);
      hello = true;
      return;
    }
    const out = fromDesk(d);
    if (!out) return;
    if (out.type === 'support-open') open = true;
    if (out.type === 'support-close') open = false;
    chrome.runtime.sendMessage(out, () => void chrome.runtime.lastError);
  });
  // The page goes away (also into the back-forward cache): the view must not see the next page.
  window.addEventListener('pagehide', () => {
    if (!open) return;
    open = false;
    chrome.runtime.sendMessage({type: 'support-close'}, () => void chrome.runtime.lastError);
  });

  chrome.runtime.onMessage.addListener((msg, sender, answer) => {
    if (!msg || sender.id !== chrome.runtime.id || msg.type !== 'support-to-desk' || msg.origin !== location.origin ||
        !msg.message || typeof msg.message !== 'object') return false;
    const out = toDesk(msg.message, msg.address);
    if (out) window.postMessage(Object.assign({source: 'thinclient'}, out), location.origin);
    // P107: a report's state reached a Desk page that said its hello: it counts as heard
    if (out && out.type === 'report-state' && hello && typeof answer === 'function') answer({posted: true});
    return false;
  });
})();
