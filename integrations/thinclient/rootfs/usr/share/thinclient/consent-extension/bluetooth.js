// P281: the desk's side of a page's passkey sign-in on a PC whose Bluetooth is shared between its desks. Carries the
// asks of bluetooth-main.js (the page's own world) to the extension's helper and back, and shows the agreed texts
// (owner, 18 December 2026), nothing else:
//   another desk is signing in now: "Phone sign-in is in use on another desk. It will be free in a moment." (the page
//   tries again by itself);
//   Bluetooth not working on this PC: "Phone sign-in is not available on this PC right now. Ask your administrator."
// Bluetooth free: nothing new. The text goes away when the sign-in goes on or ends.
(() => {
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
      host.style.cssText = 'all:initial;position:fixed;z-index:2147483646;left:0;right:0;top:0;pointer-events:none';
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

  window.addEventListener('message', (e) => {
    if (e.source !== window || !e.data || e.data.type !== 'thinclient-bt-ask') return;
    const {ask, id} = e.data;
    if ((ask !== 'want' && ask !== 'done') || typeof id !== 'string') return;
    chrome.runtime.sendMessage({type: 'bluetooth', ask}, (reply) => {
      void chrome.runtime.lastError;
      const state = reply && typeof reply.state === 'string' ? reply.state : 'none';
      show(ask === 'done' ? '' : state);
      window.postMessage({type: 'thinclient-bt-answer', id, state}, location.origin);
    });
  });
})();
