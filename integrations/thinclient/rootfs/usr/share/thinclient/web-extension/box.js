// 28 December 2026 (tcbox.py): carries box-main.js's marks (a message box open or closed, its kind only) from every
// frame to the extension's background, which passes on only those of the Desk's window. The two scripts meet on a
// private element before any script of the page runs (see box-main.js); an element still on the page (box-main.js never
// took it) could be reached by the page: then nothing is passed on. Each frame has its own line to the background,
// opened at its first box and closed by the browser when the frame goes, so a box whose "closed" never came (its frame
// gone, its page left) is forgotten with its frame.
(() => {
  const root = document.documentElement;
  if (!root) return;
  const TAG = 'thinclient-box-link';
  let link = null;
  for (const child of root.children) {
    if (child.localName === TAG) { link = child; break; }
  }
  if (link) link.remove();
  else { link = document.createElement(TAG); root.append(link); }

  const KINDS = ['alert', 'confirm', 'prompt', 'leave'];
  let line = null;
  link.addEventListener('thinclient-box', (e) => {
    if (link.isConnected) return;
    let msg = null;
    try { msg = JSON.parse(e.detail); } catch (err) { return; }
    if (!msg || typeof msg.open !== 'boolean' || !KINDS.includes(msg.kind)) return;
    try {
      if (!line) {
        if (!msg.open) return;
        line = chrome.runtime.connect({name: 'thinclient-box'});
        line.onDisconnect.addListener(() => { line = null; });
      }
      line.postMessage({open: msg.open, kind: msg.kind});
    } catch (err) { line = null; }
  });

  // P198 fault reports: a print window (its preview, from the page's print() or Ctrl+P) stops the page as a box does,
  // so the fault watch leaves the page alone while it is open. Its own line ("thinclient-print"), told only to the
  // watch: it is no message box for the Desk (tcbox.py). The browser's own events, before and after printing.
  let printLine = null;
  window.addEventListener('beforeprint', () => {
    try {
      if (!printLine) {
        printLine = chrome.runtime.connect({name: 'thinclient-print'});
        printLine.onDisconnect.addListener(() => { printLine = null; });
      }
      printLine.postMessage({open: true});
    } catch (err) { printLine = null; }
  });
  window.addEventListener('afterprint', () => {
    try { if (printLine) printLine.postMessage({open: false}); } catch (err) { printLine = null; }
  });
})();
