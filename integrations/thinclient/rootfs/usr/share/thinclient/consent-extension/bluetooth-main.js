// P281: Bluetooth shared between the desks of one PC (owner, 18 December 2026). Runs in the page's own world (the
// manifest's "world": "MAIN"), before the page's scripts. When a page asks for a passkey (navigator.credentials.get
// with publicKey; not the address bar's passkey suggestions, mediation "conditional"), the desk first borrows the PC's
// Bluetooth for the phone sign-in: bluetooth.js asks the desk and draws the agreed texts. Then the browser's own passkey
// prompt opens, as before. When it ends (signed in, cancelled or failed), the Bluetooth goes back to the PC.
// Outside a desk VM the answer is "none" and the prompt opens at once, as before.
// P310 (owner, 20 December 2026: lend it to the desk whose website asks for a passkey, the same way as for our own
// sign-in): also navigator.credentials.create (a site making a passkey), in every frame (a site's sign-in inside
// another site's frame), and in the Web app's browser too (the same file in its extension). Chromium decides whether
// the phone option exists when the request starts, so the real call waits until the desk has the Bluetooth.
// P310 review (20 December 2026): only this wrapper, during a real passkey call, can ask. The asks no longer go through
// window.postMessage (any script of the page could send one): this script and bluetooth.js (the extension's own world)
// meet on a private element before any script of the page runs (the first of the two makes it and leaves it on the
// page's root element, the second takes it off), and talk only by events on that element, which no page script can
// reach. The browser functions used for it are kept from before the page's scripts ran.
(() => {
  const creds = navigator.credentials;
  const root = document.documentElement;
  if (!creds || !root) return;
  const TAG = 'thinclient-bt-link';
  const Custom = CustomEvent;
  const dispatch = EventTarget.prototype.dispatchEvent;
  const listen = EventTarget.prototype.addEventListener;
  const unlisten = EventTarget.prototype.removeEventListener;
  const detailOf = Object.getOwnPropertyDescriptor(CustomEvent.prototype, 'detail').get;
  const stringify = JSON.stringify;
  const parse = JSON.parse;
  const later = setTimeout;
  const stopTimer = clearTimeout;

  // The meeting: take the element bluetooth.js left, or leave one for it.
  let link = null;
  for (const child of root.children) {
    if (child.localName === TAG) { link = child; break; }
  }
  if (link) link.remove();
  else { link = document.createElement(TAG); root.append(link); }

  let seq = 0;

  function ask(what) {
    return new Promise((resolve) => {
      const id = `${++seq}`;
      const timer = later(() => { unlisten.call(link, 'thinclient-bt-answer', on); resolve('none'); }, 4000);
      function on(e) {
        let msg = null;
        try { msg = parse(detailOf.call(e)); } catch (err) { return; }
        if (!msg || msg.id !== id) return;
        stopTimer(timer);
        unlisten.call(link, 'thinclient-bt-answer', on);
        resolve(typeof msg.state === 'string' ? msg.state : 'none');
      }
      listen.call(link, 'thinclient-bt-answer', on);
      dispatch.call(link, new Custom('thinclient-bt-ask', {detail: stringify({ask: what, id})}));
    });
  }

  const pause = (ms) => new Promise((resolve) => later(resolve, ms));

  async function borrow(signal) {
    for (;;) {
      if (signal && signal.aborted) return;
      const state = await ask('want');
      // ready: the desk has the Bluetooth; none: not a desk VM; unavailable: the text is shown, the prompt opens anyway
      // (a security key still works)
      if (state !== 'wait' && state !== 'busy') return;
      await pause(state === 'busy' ? 3000 : 700);   // busy: "It will be free in a moment." and the page tries again
    }
  }

  // A real passkey request has a challenge (and, to make one, the site and the person); anything else goes straight to
  // the browser, which refuses it, without borrowing the Bluetooth.
  function real(name, options) {
    const key = options && options.publicKey;
    if (!key || options.mediation === 'conditional' || !key.challenge) return false;
    return name === 'get' || !!(key.rp && key.user);
  }

  function wrap(name) {
    if (typeof creds[name] !== 'function') return;
    const original = creds[name].bind(creds);
    creds[name] = ({[name](options) {   // keeps the function's own name ("get", "create")
      if (!real(name, options)) return original(options);
      return borrow(options.signal).then(() => original(options)).finally(() => { ask('done'); });
    }})[name];
  }

  wrap('get');
  wrap('create');
})();
