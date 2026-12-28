// 28 December 2026 (tcbox.py): carries box-main.js's marks (a message box open or closed, its kind only) from every
// frame to the extension's background, which passes on only those of the Desk's window. The two scripts meet on a
// private element before any script of the page runs (see box-main.js); an element still on the page (box-main.js never
// took it) could be reached by the page: then nothing is passed on.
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
  link.addEventListener('thinclient-box', (e) => {
    if (link.isConnected) return;
    let msg = null;
    try { msg = JSON.parse(e.detail); } catch (err) { return; }
    if (!msg || typeof msg.open !== 'boolean' || !KINDS.includes(msg.kind)) return;
    try { chrome.runtime.sendMessage({type: 'box', open: msg.open, kind: msg.kind}); } catch (err) { /* none */ }
  });
})();
