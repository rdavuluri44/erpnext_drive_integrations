// P422 (owner, 1 January 2027): signing in on the thin client with the two characters the company phone app shows.
// The extension's own world, in the top frame of the sign-in service's flow pages (/if/flow/...); the background lets
// it do anything only on our own sign-in host (desk.json's signin_hosts). Today's sign-in page stays the page.
//
// - When the page's passkey step starts (phone-signin-main.js asks "hold"), the helper's last "offered" answer
//   decides, waited for at most OFFERED_MS (3 s): on (the server offers sign_in and this PC's Bluetooth listens;
//   without a working or switched-on radio today's page, 1 January 2027), the call is held and our card stands where
//   the step would have opened Chromium's dialog: "Initiate login on your phone" and "Show QR". Off, unknown, no
//   answer in time, an error, or any page not on our sign-in host: the call goes on at once, exactly as today, with no
//   line, no field and no button. So the QR never comes and then goes.
// - "Show QR" starts exactly today's passkey step (Chromium's own dialog), for everybody (owner, 1 January 2027:
//   "normal qr continues to work until android app is launched / apple users will get eventually / guests always use
//   it this way"). Our card goes, and no field opens on this page any more. A call held longer than HOLD_MOST_MS (the
//   sign-in service's question may have run out) is not let go: the page loads again and that load's passkey step
//   starts at once, with no hold.
// - While the helper says a start was heard ("phone-field" {seconds_left}), a field for two characters and a bar for
//   the seconds left show below the line. Letters and digits only, small ones count as large: 2 to 9 and A to Z
//   without I, L and O. After the seconds the field takes no keys and goes.
// - Two characters typed: a bar, and only now (the flow's start replaces the running sign-in plan in this browser, so
//   never earlier) GET the sign-in service's computer-signin flow, in this browser with its cookies: F is the initial
//   value of its field "browser". The characters and F go to the helper ("phone-typed"), which asks the ERP; its
//   answer is the note and N, 16 small hex digits, of the start the note belongs to (with two people near one PC it
//   may not be the start the field opened for, so N comes only from that answer). Then POST {component, browser: F,
//   note, number: N} to the same address, in the body. xak-flow-redirect: this browser is signed in; on to the Desk's
//   ordinary sign-in (the flow page's own "next"). Anything else: the page loads anew (today's sign-in page) and says
//   "Wrong code. Start again on your phone." or "Not signed in. Start again on your phone." at rest.
// - N and the note are never put into an address, the history, a log or the console; they live in this function's
//   memory only, and go to the sign-in service in a request's body.
//
// The helper's side (thinclient-consent-host, P422 part A), through the background: "phone-offered" -> {sign_in,
// listening}, asked at the page's load and every OFFERED_EVERY_MS;
// "phone-field" {seconds_left} to the page (0: over); "phone-typed" {characters, browser} -> {note, number} or {code},
// after the helper's own {wait} and "state" asks; "phone-end" {end: signed_in | failed}; "phone-qr" {on} while the QR
// step runs (so the helper knows this desk's Bluetooth is lent for it).
(() => {
  if (window !== window.top || !/^\/if\/flow\//.test(location.pathname)) return;
  const root = document.documentElement;
  if (!root) return;
  const TAG = 'thinclient-phone-link';
  let link = null;
  for (const child of root.children) {
    if (child.localName === TAG) { link = child; break; }
  }
  if (link) link.remove();
  else { link = document.createElement(TAG); root.append(link); }

  // "Initiate login on your phone" is the owner's line (1 January 2027); the rest are our own short texts (owner,
  // 1 January 2027: "skip checking texts with me. keep them short and relevant"), on the owner's review list.
  const TEXTS = {
    line: 'Initiate login on your phone',
    qr: 'Show QR',
    wrong: 'Wrong code. Start again on your phone.',
    failed: 'Not signed in. Start again on your phone.',
  };
  const ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ';
  const OFFERED_MS = 3000;          // the longest wait for the helper's "offered" answer (contract: 3 seconds)
  const OFFERED_EVERY_MS = 5000;    // asked again this often while the page stands (the helper answers from memory)
  const HOLD_MOST_MS = 5 * 60 * 1000;   // a held passkey question older than this may have run out: load the page anew
  const NOTE_MS = 35000;            // from the typing to the note at most (the contract's 30 s, and a little)
  const FIELD_MOST = 60;            // seconds left a field may be opened with (the code lives 15)
  const EXECUTOR = '/api/v3/flows/executor/computer-signin/';
  const QR_NOW = 'thinclient-phone-qr-now';   // session storage: the next load's passkey step starts at once
  const SAID = 'thinclient-phone-said';       // session storage: the next load says why the last try did not work

  let heldId = null;                // the passkey call held now
  let heldAt = 0;
  let released = false;             // "Show QR" was pressed on this page: every later call goes on at once
  let running = false;              // a code sign-in runs
  let fieldOpen = false;
  let until = 0;
  let host = null;                  // our card (below)
  let parts = null;

  let qrNow = false;
  let said = '';
  try {
    if (sessionStorage.getItem(QR_NOW)) { sessionStorage.removeItem(QR_NOW); qrNow = true; }
    said = sessionStorage.getItem(SAID) || '';
    sessionStorage.removeItem(SAID);
  } catch (e) { /* no storage: nothing said */ }

  // On only while the server offers the way (sign_in) AND this PC's Bluetooth listens (listening): without a working
  // or switched-on radio, today's page with the QR starting by itself (1 January 2027). Asked when the page loads and
  // every OFFERED_EVERY_MS while it stands, so a radio that comes back brings the line back at the next passkey call; a
  // QR question that runs is never taken away, and one held while the radio goes is let go at once, as today.
  let offered = null;               // null: not known yet; then true or false
  let desk = '';
  const whenOffered = [];
  function askOffered() {
    if (running) return;
    chrome.runtime.sendMessage({type: 'phone-offered'}, (a) => {
      void chrome.runtime.lastError;
      offered = !!(a && a.sign_in === true && a.listening === true);
      if (a && typeof a.desk === 'string') desk = a.desk;
      whenOffered.splice(0).forEach((f) => f());
      if (!offered && heldId !== null) letGo();
    });
  }
  askOffered();
  setInterval(askOffered, OFFERED_EVERY_MS);
  const toHost = (msg, ms) => new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), ms);
    chrome.runtime.sendMessage(msg, (a) => { void chrome.runtime.lastError; clearTimeout(timer); resolve(a || null); });
  });

  function answer(id, what) {
    link.dispatchEvent(new CustomEvent('thinclient-phone-answer', {detail: JSON.stringify({id, answer: what})}));
  }

  function decide(id) {
    if (qrNow || released || heldId !== null) { answer(id, 'go'); return; }
    let done = false;
    const settle = () => {
      if (done) return;
      done = true;
      if (offered === true) {
        heldId = id;
        heldAt = Date.now();
        answer(id, 'hold');
        draw();
      } else {
        answer(id, 'go');
      }
    };
    if (offered !== null) { settle(); return; }
    whenOffered.push(settle);
    setTimeout(() => { if (!done) { done = true; answer(id, 'go'); } }, OFFERED_MS);
  }

  const started = new Set();       // the calls whose step (Chromium's QR) runs now
  link.addEventListener('thinclient-phone-ask', (e) => {
    if (link.isConnected) return;   // an element the page can reach: nothing is answered
    let msg = null;
    try { msg = JSON.parse(e.detail); } catch (err) { return; }
    const {ask, id} = msg || {};
    if (typeof id !== 'string') return;
    if (ask === 'hold') decide(id);
    else if (ask === 'start') { started.add(id); phoneQr(true); }   // today's step runs: Chromium's QR
    else if (ask === 'settled' || ask === 'gone') {
      if (heldId === id) { heldId = null; hide(); }
      if (started.delete(id)) phoneQr(false);
    }
  });
  function phoneQr(on) {
    chrome.runtime.sendMessage({type: 'phone-qr', on}, () => void chrome.runtime.lastError);
  }

  // ---- our card, in a closed shadow root so the page's styles cannot change it ----
  function draw() {
    if (host) return;
    host = document.createElement('div');
    host.style.cssText = 'all:initial;position:fixed;z-index:2147483645;inset:0;display:flex;align-items:center;' +
      'justify-content:center;pointer-events:none';
    const shadow = host.attachShadow({mode: 'closed'});
    const style = document.createElement('style');
    style.textContent =
      '.card{pointer-events:auto;background:#fff;color:#1f2328;border-radius:12px;box-shadow:0 8px 32px rgba(0,0,0,.25);' +
      'padding:28px 32px;min-width:300px;max-width:420px;display:flex;flex-direction:column;align-items:center;gap:16px;' +
      'font:18px/1.4 "DejaVu Sans",sans-serif;text-align:center}' +
      'p{margin:0}.said{font-size:16px;color:#57606a}' +
      'input{width:4.2em;font:600 26px/1.2 "DejaVu Sans Mono",monospace;text-align:center;letter-spacing:.35em;' +
      'text-transform:uppercase;padding:8px 6px;border:2px solid #57606a;border-radius:8px}' +
      'input:focus{outline:3px solid #6ea8fe;outline-offset:2px}' +
      '.bar{width:220px;height:6px;border-radius:3px;background:#d0d7de;overflow:hidden}' +
      '.bar>i{display:block;height:100%;width:100%;background:#1a73e8;transform-origin:left}' +
      '.bar.busy>i{width:35%;animation:go 1.2s ease-in-out infinite}' +
      '@keyframes go{from{transform:translateX(-100%)}to{transform:translateX(290%)}}' +
      'button{font:inherit;padding:10px 28px;border:0;border-radius:6px;background:#1a73e8;color:#fff;cursor:pointer}' +
      '[hidden]{display:none!important}';
    const card = document.createElement('div');
    card.className = 'card';
    const line = document.createElement('p');
    line.textContent = TEXTS.line;
    const field = document.createElement('input');
    field.maxLength = 2;
    field.autocomplete = 'off';
    field.spellcheck = false;
    field.setAttribute('aria-label', TEXTS.line);
    const bar = document.createElement('div');
    bar.className = 'bar';
    const fill = document.createElement('i');
    bar.append(fill);
    const busy = document.createElement('div');
    busy.className = 'bar busy';
    busy.setAttribute('role', 'progressbar');
    busy.append(document.createElement('i'));
    const note = document.createElement('p');
    note.className = 'said';
    const qr = document.createElement('button');
    qr.type = 'button';
    qr.textContent = TEXTS.qr;
    field.hidden = bar.hidden = busy.hidden = true;
    note.hidden = !TEXTS[said] || (said !== 'wrong' && said !== 'failed');
    if (!note.hidden) note.textContent = TEXTS[said];
    card.append(line, field, bar, busy, note, qr);
    shadow.append(style, card);
    // the page's own keys (Enter on its form) never see what is typed here
    card.addEventListener('keydown', (e) => e.stopPropagation());
    field.addEventListener('input', typedIn);
    qr.addEventListener('click', showQr);
    parts = {field, bar, fill, busy, note, qr};
    (document.body || document.documentElement).append(host);
  }
  function hide() {
    closeField();
    if (host) { host.remove(); host = null; parts = null; }
  }

  // ---- "Show QR": today's passkey step ----
  function showQr(e) {
    if (!e.isTrusted || heldId === null || running) return;
    if (Date.now() - heldAt > HOLD_MOST_MS) {
      let kept = false;
      try { sessionStorage.setItem(QR_NOW, '1'); kept = true; } catch (err) { /* no storage: let it go now */ }
      if (kept) { location.reload(); return; }
    }
    released = true;
    letGo();
  }
  // The held call goes on: "Show QR", or the way went off meanwhile (no radio any more): today's step.
  function letGo() {
    if (heldId === null || running) return;
    const id = heldId;
    heldId = null;
    hide();
    link.dispatchEvent(new CustomEvent('thinclient-phone-release', {detail: JSON.stringify({id})}));
  }

  // ---- the field ----
  chrome.runtime.onMessage.addListener((msg) => {
    if (!msg || msg.type !== 'phone-field') return;
    const s = msg.seconds_left;
    if (Number.isInteger(s) && s > 0 && s <= FIELD_MOST) openField(s);
    else if (!running) closeField();
  });
  function openField(seconds) {
    if (!parts || heldId === null || released || running) return;   // the QR or a sign-in runs: no field
    until = performance.now() + seconds * 1000;
    const total = seconds * 1000;
    parts.note.hidden = true;
    parts.field.hidden = parts.bar.hidden = false;
    parts.field.disabled = false;
    if (!fieldOpen) {
      fieldOpen = true;
      parts.field.value = '';
      parts.field.focus();
      const step = () => {
        if (!fieldOpen || !parts) return;
        const left = until - performance.now();
        if (left <= 0) { closeField(); return; }   // after the seconds the field takes no keys
        parts.fill.style.transform = 'scaleX(' + Math.min(1, left / total) + ')';
        requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    }
  }
  function closeField() {
    fieldOpen = false;
    if (!parts) return;
    parts.field.disabled = true;
    parts.field.value = '';
    parts.field.hidden = parts.bar.hidden = true;
  }
  function typedIn(e) {
    const field = e.target;
    const typed = field.value.toUpperCase().split('').filter((c) => ALPHABET.includes(c)).join('').slice(0, 2);
    field.value = typed;
    if (!fieldOpen || running || typed.length !== 2 || performance.now() >= until) return;
    signIn(typed);
  }

  // ---- the computer sign-in, in this browser with its own cookies ----
  function cookie(name) {
    const hit = document.cookie.split('; ').find((c) => c.startsWith(name + '='));
    return hit ? decodeURIComponent(hit.slice(name.length + 1)) : '';
  }
  async function step(body) {
    const init = {method: body ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
                  headers: {Accept: 'application/json'}};
    if (body) {
      init.headers['Content-Type'] = 'application/json';
      const csrf = cookie('authentik_csrf');
      if (csrf) init.headers['X-authentik-CSRF'] = csrf;
      init.body = JSON.stringify(body);
    }
    const answer = await fetch(location.origin + EXECUTOR, init);   // the flow's own address, never a query
    if (answer.status !== 200) return null;
    const parsed = await answer.json();
    return parsed && typeof parsed === 'object' ? parsed : null;
  }
  function browserOf(challenge) {
    if (!challenge || challenge.component !== 'ak-stage-prompt' || !Array.isArray(challenge.fields)) return '';
    const f = challenge.fields.find((x) => x && x.field_key === 'browser');
    return f && typeof f.initial_value === 'string' && /^[0-9a-f]{32}$/.test(f.initial_value) ? f.initial_value : '';
  }
  async function signIn(characters) {
    running = true;
    closeField();
    parts.busy.hidden = false;
    parts.qr.hidden = true;
    let ok = false;
    let wrong = false;
    try {
      const browser = browserOf(await step(null));
      if (browser) {
        const a = await toHost({type: 'phone-typed', characters, browser}, NOTE_MS);
        if (a && a.code === 'wrong_code') {
          wrong = true;
        } else if (a && typeof a.note === 'string' && a.note.length >= 1 && a.note.length <= 1000 &&
                   typeof a.number === 'string' && /^[0-9a-f]{16}$/.test(a.number)) {
          const last = await step({component: 'ak-stage-prompt', browser, note: a.note, number: a.number});
          ok = !!last && last.component === 'xak-flow-redirect';   // its "to" is not followed
        }
      }
    } catch (err) {
      ok = false;   // nothing of it is written anywhere
    }
    chrome.runtime.sendMessage({type: 'phone-end', end: ok ? 'signed_in' : 'failed'}, () => void chrome.runtime.lastError);
    if (ok) { goOn(); return; }
    try { sessionStorage.setItem(SAID, wrong ? 'wrong' : 'failed'); } catch (err) { /* said nowhere */ }
    location.reload();   // today's sign-in page anew (its own plan), with the text at rest
  }
  // Signed in: on to the Desk's ordinary sign-in, the flow page's own "next" (an address on this site), else the Desk.
  function goOn() {
    const next = new URLSearchParams(location.search).get('next') || '';
    if (/^\/(?![\/\\])/.test(next)) location.assign(next);
    else location.assign(desk || '/');
  }
})();
