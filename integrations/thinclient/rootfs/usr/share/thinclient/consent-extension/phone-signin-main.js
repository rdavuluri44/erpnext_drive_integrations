// P422 (owner, 1 January 2027): signing in with the two characters the company phone app shows. Runs in the page's
// own world (the manifest's "world": "MAIN"), before the page's scripts, in the top frame only, on the sign-in
// service's flow pages (/if/flow/...). Loaded after bluetooth-main.js, so it wraps that one's wrapper: the Bluetooth is
// borrowed only once the passkey step really starts.
//
// Today the sign-in service's passkey step (authentik's ak-stage-authenticator-validate with a webauthn question)
// calls navigator.credentials.get as soon as it is drawn, and Chromium's own dialog with the QR code opens. With the
// code way on, that call is held here until "Show QR" is pressed (phone-signin.js draws it); nothing else of the step
// changes. Whether to hold is decided by phone-signin.js alone (the extension's own world): only on our own sign-in
// host, only when the thin client's helper says the way is on, and it answers within 3 seconds; off, unknown or no
// answer: the call goes on at once, exactly as today. Calls with mediation "conditional" (the address bar's passkey
// suggestions) and calls without a challenge are never held.
//
// As bluetooth-main.js: this script and phone-signin.js meet on a private element before any script of the page
// runs and talk only by events on it, which no page script can reach; the browser functions used are kept from
// before the page's scripts ran. Nothing of the call's options leaves this world.
(() => {
  if (window !== window.top || !/^\/if\/flow\//.test(location.pathname)) return;
  const creds = navigator.credentials;
  const root = document.documentElement;
  if (!creds || !root || typeof creds.get !== 'function') return;
  const TAG = 'thinclient-phone-link';
  const ASK_MS = 3500;   // phone-signin.js answers within 3 s; if it never does, the call goes on (a little later)
  const Custom = CustomEvent;
  const dispatch = EventTarget.prototype.dispatchEvent;
  const listen = EventTarget.prototype.addEventListener;
  const unlisten = EventTarget.prototype.removeEventListener;
  const detailOf = Object.getOwnPropertyDescriptor(CustomEvent.prototype, 'detail').get;
  const stringify = JSON.stringify;
  const parse = JSON.parse;
  const later = setTimeout;
  const stopTimer = clearTimeout;
  const Abort = DOMException;

  let link = null;
  for (const child of root.children) {
    if (child.localName === TAG) { link = child; break; }
  }
  if (link) link.remove();
  else { link = document.createElement(TAG); root.append(link); }

  let seq = 0;
  function tell(what, id) {
    dispatch.call(link, new Custom('thinclient-phone-ask', {detail: stringify({ask: what, id})}));
  }

  // 'hold' or 'go' for this call
  function ask(id) {
    return new Promise((resolve) => {
      const timer = later(() => { unlisten.call(link, 'thinclient-phone-answer', on); resolve('go'); }, ASK_MS);
      function on(e) {
        let msg = null;
        try { msg = parse(detailOf.call(e)); } catch (err) { return; }
        if (!msg || msg.id !== id) return;
        stopTimer(timer);
        unlisten.call(link, 'thinclient-phone-answer', on);
        resolve(msg.answer === 'hold' ? 'hold' : 'go');
      }
      listen.call(link, 'thinclient-phone-answer', on);
      tell('hold', id);
    });
  }

  // held until "Show QR" (phone-signin.js's "release"); the page's own abort still ends it, as the browser would
  function held(id, signal) {
    return new Promise((resolve, reject) => {
      function on(e) {
        let msg = null;
        try { msg = parse(detailOf.call(e)); } catch (err) { return; }
        if (!msg || msg.id !== id) return;
        unlisten.call(link, 'thinclient-phone-release', on);
        resolve();
      }
      listen.call(link, 'thinclient-phone-release', on);
      if (signal) {
        if (signal.aborted) { unlisten.call(link, 'thinclient-phone-release', on); reject(new Abort('The operation was aborted.', 'AbortError')); return; }
        signal.addEventListener('abort', () => {
          unlisten.call(link, 'thinclient-phone-release', on);
          tell('gone', id);
          reject(new Abort('The operation was aborted.', 'AbortError'));
        }, {once: true});
      }
    });
  }

  function real(options) {
    const key = options && options.publicKey;
    return !!(key && options.mediation !== 'conditional' && key.challenge);
  }

  const original = creds.get.bind(creds);
  creds.get = ({get(options) {   // keeps the function's own name
    if (!real(options)) return original(options);
    const id = `${++seq}`;
    return ask(id).then((answer) => (answer === 'hold' ? held(id, options.signal) : null))
      .then(() => { tell('start', id); return original(options); })
      .finally(() => { tell('settled', id); });
  }}).get;
})();
