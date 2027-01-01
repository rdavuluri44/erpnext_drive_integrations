// P198 fault reports, the Browser's websites (review of b1ed33b01): the fault watch in background.js leaves a page
// alone while a "Leave site?" box or a print window stops it. Only the browser's own events, heard in the extension's
// own world: nothing is put into the page's world and nothing of the page is changed (no wrapped alert or
// preventDefault, no element), so a website cannot see that it is watched. An alert, confirm or prompt left open is
// not seen here: a page that stands still behind one for 15 seconds is reported as hung, and that is accepted.
// - "Leave site?": the browser sends a trusted "beforeunload" before it asks; the mark opens then and closes from a
//   timer, which runs only after the question is answered and the page stays (a page that goes takes its frame, and
//   the line with it);
// - a print window (its preview, from the page's print() or Ctrl+P): before and after printing.
// The kind only, on a line of its own frame. Written with AI assistance (Claude).
(() => {
  const lines = {};
  function tell(name, open) {
    try {
      if (!lines[name]) {
        if (!open) return;
        const line = chrome.runtime.connect({name});
        line.onDisconnect.addListener(() => { if (lines[name] === line) delete lines[name]; });
        lines[name] = line;
      }
      lines[name].postMessage({open});
    } catch (err) { delete lines[name]; }
  }
  window.addEventListener('beforeunload', (e) => {
    if (!e.isTrusted) return;
    tell('thinclient-box', true);
    setTimeout(() => { tell('thinclient-box', false); }, 0);
  });
  window.addEventListener('beforeprint', () => { tell('thinclient-print', true); });
  window.addEventListener('afterprint', () => { tell('thinclient-print', false); });
})();
