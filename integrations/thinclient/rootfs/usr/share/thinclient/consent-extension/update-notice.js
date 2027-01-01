// P258 (owner, 15 December 2026: "when a delta is installed, can we give a small popup asking them to reboot to get new
// updates?"): once an update is written into the spare slot, a small notice in the bottom-left corner of the kiosk's
// page (the Desk, the sign-in page, the enrolment page): "An update is ready. Restart to finish it." with Restart now
// and Later. It sits in a closed shadow root, never takes the keyboard focus (nothing is focused, and a press on it keeps
// the focus where it was) and covers nothing but its corner. The buttons count only for a real click (isTrusted).
//
// Restart now: on the Desk (its sign-out button #ph-signout is in the page), the thin client is told to restart once
// the person has signed out, then the Desk's own sign-out runs, with its notices (Web downloads not saved yet, unsaved
// work); "Stay signed in" there restarts nothing. Elsewhere (nobody signed in) the PC restarts at once. Later: the
// notice comes back after update.remind_hours. The PC never restarts by itself.
(() => {
  if (window.top !== window || window.opener) return;   // the kiosk's own window only, not the Desk's pop-ups
  let host = null;
  let note = null;
  // The only lines shown after Restart now (= thinclient-consent-host's UPDATE_TEXTS); any other answer: FAILED.
  const SAID = ['There is no update waiting.', 'An update is being written. Try again in a minute.',
    'Sign out first, then restart.', 'No answer yet. The PC may still restart.'];
  const FAILED = 'The restart could not be started. Try again in a minute.';
  const css = `
    .card{position:fixed;left:16px;bottom:16px;z-index:2147483646;max-width:340px;padding:12px 14px;border-radius:10px;
      background:#1f3a5f;color:#fff;font:14px/1.4 system-ui,sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.35);pointer-events:auto}
    .card p{margin:0 0 10px}.card small{display:block;margin:-4px 0 10px;color:#ffd8a8}
    button{font:inherit;padding:6px 14px;border-radius:7px;border:0;margin-right:8px;cursor:pointer}
    .now{background:#e8731a;color:#fff}.later{background:#d0d7de;color:#111}`;

  function clear() { if (host) { host.remove(); host = null; note = null; } }

  function button(cls, text, onPress) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = cls; b.textContent = text; b.tabIndex = -1;
    b.addEventListener('mousedown', (e) => e.preventDefault());   // the focus stays where the person was typing
    b.addEventListener('click', (e) => { if (e.isTrusted) onPress(); });
    return b;
  }

  function say(text) { if (note) { note.textContent = text; note.hidden = !text; } }

  function restart() {
    const signout = document.getElementById('ph-signout');
    say('');
    chrome.runtime.sendMessage({type: 'update-restart', signout: !!signout}, (r) => {
      void chrome.runtime.lastError;
      if (!r || !r.ok) { say(r && SAID.includes(r.message) ? r.message : FAILED); return; }
      if (r.restart === 'after-sign-out' && signout) { clear(); signout.click(); return; }
      say('Restarting…');
    });
  }

  function draw(state) {
    if (host) return;
    host = document.createElement('div');
    host.style.cssText = 'all:initial;position:fixed;z-index:2147483646;left:0;bottom:0;width:0;height:0';
    const root = host.attachShadow({mode: 'closed'});
    const style = document.createElement('style'); style.textContent = css;
    const card = document.createElement('div'); card.className = 'card'; card.setAttribute('role', 'status');
    const p = document.createElement('p'); p.textContent = state.text || 'An update is ready. Restart to finish it.';
    note = document.createElement('small'); note.hidden = true;
    card.append(p, note, button('now', 'Restart now', restart),
      button('later', 'Later', () => { clear(); chrome.runtime.sendMessage({type: 'update-later'}); }));
    // The person's colours (P198; colours.js): the card in the bar's colour, Later as a plain button; Restart now stays
    // amber. The default before the sign-in and outside the Desk.
    const paint = document.createElement('style');
    const dress = () => { const c = tcLook.values(); paint.textContent = `.card{background:${c.bar};color:${c.barText}}` +
      `.later{background:${c.hover};color:${c.text}}`; };
    dress();
    tcLook.on(() => { if (paint.isConnected) dress(); });
    root.append(style, paint, card);
    (document.body || document.documentElement).append(host);
  }

  function show(state) {
    if (!state || state.type !== 'update') return;
    if (state.show) draw(state); else clear();
  }

  chrome.runtime.onMessage.addListener((msg) => show(msg));
  chrome.runtime.sendMessage({type: 'update-hello'}, (msg) => { void chrome.runtime.lastError; show(msg); });
})();
