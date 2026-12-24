// P281: the desk's side of a page's passkey sign-in on a PC whose Bluetooth is shared between its desks. Carries the
// asks of bluetooth-main.js (the page's own world) to the extension's helper and back, and shows the agreed texts
// (owner, 18 December 2026), nothing else:
//   another desk is signing in now: "Phone sign-in is in use on another desk. It will be free in a moment." (the page
//   tries again by itself);
//   Bluetooth not working on this PC: "Phone sign-in is not available on this PC right now. Ask your administrator."
// Bluetooth free: nothing new. The text goes away when the sign-in goes on or ends.
// P310 (20 December 2026): the same file runs in the Web app's extension and in every frame; a frame inside the page
// does not draw the text itself: its extension's background sends it to the page's top frame ("bluetooth-show").
// P310 review (20 December 2026): asks come only from bluetooth-main.js, by events on a private element the two scripts
// share before any script of the page runs (see there); window.postMessage is no longer listened to, so a page cannot
// ask for the Bluetooth without a real passkey call. An element still on the page (bluetooth-main.js never took it)
// could be reached by the page: then nothing is asked.
(() => {
  const root = document.documentElement;
  if (!root) return;
  const TAG = 'thinclient-bt-link';
  let link = null;
  for (const child of root.children) {
    if (child.localName === TAG) { link = child; break; }
  }
  if (link) link.remove();
  else { link = document.createElement(TAG); root.append(link); }

  const TEXTS = {
    busy: 'Phone sign-in is in use on another desk. It will be free in a moment.',
    unavailable: 'Phone sign-in is not available on this PC right now. Ask your administrator.',
  };
  let host = null;
  let line = null;

  function show(state) {
    const text = TEXTS[state];
    if (!text) {
      if (host) { host.remove(); host = null; line = null; }
      return;
    }
    if (!host) {
      host = document.createElement('div');
      // At the bottom: the browser's own passkey prompt opens at the top centre and covered the text there (seen in the
      // virtual-PC round of 18 December 2026).
      host.style.cssText = 'all:initial;position:fixed;z-index:2147483646;left:0;right:0;bottom:0;pointer-events:none';
      const root = host.attachShadow({mode: 'closed'});
      const style = document.createElement('style');
      style.textContent = '.bar{margin:16px auto;max-width:640px;background:#1f2937;color:#fff;border-radius:10px;' +
        'padding:14px 20px;font:18px sans-serif;text-align:center;box-shadow:0 6px 24px rgba(0,0,0,.35)}';
      line = document.createElement('div');
      line.className = 'bar';
      line.setAttribute('role', 'status');
      root.append(style, line);
      (document.body || document.documentElement).append(host);
    }
    line.textContent = text;
  }

  const topFrame = window === window.top;
  if (topFrame) {
    chrome.runtime.onMessage.addListener((msg) => {
      if (msg && msg.type === 'bluetooth-show') show(typeof msg.state === 'string' ? msg.state : '');
    });
  }

  link.addEventListener('thinclient-bt-ask', (e) => {
    if (link.isConnected) return;
    let msg = null;
    try { msg = JSON.parse(e.detail); } catch (err) { return; }
    const {ask, id} = msg || {};
    if ((ask !== 'want' && ask !== 'done') || typeof id !== 'string') return;
    chrome.runtime.sendMessage({type: 'bluetooth', ask}, (reply) => {
      void chrome.runtime.lastError;
      const state = reply && typeof reply.state === 'string' ? reply.state : 'none';
      if (topFrame) show(ask === 'done' ? '' : state);
      link.dispatchEvent(new CustomEvent('thinclient-bt-answer', {detail: JSON.stringify({id, state})}));
    });
  });
})();
