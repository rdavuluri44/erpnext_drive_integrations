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
// - While the helper says a start was heard (its "phone-window", asked once a second while our line stands: show, place
//   "out", seconds_left), a field for two characters and a bar for the seconds left show below the line. Letters and digits only, small ones count as large: 2 to 9 and A to Z
//   without I, L and O. After the seconds the field takes no keys and goes.
// - Two characters typed: a bar, and only now (the flow's start replaces the running sign-in plan in this browser, so
//   never earlier) GET the sign-in service's computer-signin flow, in this browser with its cookies: F is the initial
//   value of its field "browser". The characters and F go to the helper ("phone-typed"), which asks the ERP; its
//   answer (or, after {wait}, its "phone-result" asked once a second) is the note and N, 16 small hex digits, of the
//   start the note belongs to (with two people near one PC it
//   may not be the start the field opened for, so N comes only from that answer). Then POST {component, browser: F,
//   note, number: N} to the same address, in the body. xak-flow-redirect: this browser is signed in; on to the Desk's
//   ordinary sign-in (the flow page's own "next"). A refusal: the page loads anew (today's sign-in page) and says
//   "Wrong code. Start again on your phone." or "Not signed in. Start again on your phone." at rest.
// - The POST timed out (POST_MS), failed or gave an unreadable answer (server's review, 1 January 2027): the page never
//   says "Not signed in" while a login stands behind it. It asks the sign-in service in this browser who is signed in
//   (ME_PATH, ME_MS at most; no answer by then counts as not known) just before the POST and again after it.
//   Nobody before and somebody after: end "signed_in", on to the Desk's ordinary sign-in. Anything else (nobody
//   after, not known, or somebody already before): the sign-in service's own end of a session (END_PATH, its
//   invalidation flow, as thinclient-lock ends its own login) in this browser with its cookies, so no half login
//   stays behind; then end "failed" and today's sign-in page anew.
// - The line "Initiate login on your phone" is plain text (no button, not focusable), so nobody thinks it starts
//   something on the phone. Only while the PC keeps quiet (phone-window's quiet: three windows with nothing typed
//   within 5 minutes, contract draft 6) it is a real button with the same words (Tab and Enter reach it); a press
//   ends the quiet ("phone-wake") and the line is plain text again.
// - N and the note are never put into an address, the history, a log or the console; they live in this function's
//   memory only, and go to the sign-in service in a request's body.
//
// The helper's side (thinclient-consent-host and thinclient-profile-ctl, tcphone's requests), through the background,
// which keeps only their own fields: "phone-offered" {wait} -> {sign_in, listening}, asked at the page's load (wait:
// true, the helper asks the server when it keeps no answer) and every OFFERED_EVERY_MS from memory; "phone-window" ->
// {show, seconds_left, quiet}, asked every WINDOW_EVERY_MS while our line stands (nothing is pushed); "phone-typed"
// {characters, browser} -> {note, number}, {wait: true} or {code}; after wait "phone-result" -> the same, once every
// RESULT_EVERY_MS; "phone-end" {end: signed_in | failed}; "phone-qr" {on} while the QR step runs (so no field opens
// and the helper leaves this desk's Bluetooth to Chromium); "phone-wake" when the line is pressed while quiet.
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
  const WINDOW_EVERY_MS = 1000;     // the field's state, asked of the helper (local) while our line stands
  const RESULT_EVERY_MS = 1000;     // after "wait": the note asked for again (the helper asks the server once a second)
  const FIELD_MOST = 60;            // seconds left a field may be opened with (the code lives 15)
  const EXECUTOR = '/api/v3/flows/executor/computer-signin/';
  const ME_PATH = '/api/v3/core/users/me/';   // the sign-in service's "who am I" (as thinclient-lock's)
  const ME_MS = 5000;               // "who am I" at most; no answer by then: it cannot be told
  const POST_MS = 20000;            // the flow's last step at most; then who is signed in is asked
  const END_PATH = '/api/v3/flows/executor/default-invalidation-flow/';   // the sign-in service's end of a session
  const END_MS = 5000;              // that end at most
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
  let windowTimer = null;           // "phone-window" asked once a second while our card stands
  let windowAsking = false;
  let quiet = false;                // the PC keeps quiet: the line is a button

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
  let firstAsk = true;
  function askOffered() {
    if (running) return;
    const wait = firstAsk;          // only the load's ask waits for the server (3 s at most) when nothing is kept
    firstAsk = false;
    chrome.runtime.sendMessage({type: 'phone-offered', wait}, (a) => {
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
      'button.wake{padding:2px 6px;background:none;color:#1a73e8;text-decoration:underline}' +
      'button:focus{outline:3px solid #6ea8fe;outline-offset:2px}' +
      '[hidden]{display:none!important}';
    const card = document.createElement('div');
    card.className = 'card';
    const line = document.createElement('p');
    line.textContent = TEXTS.line;
    const wake = document.createElement('button');   // the same words, pressable only while the PC keeps quiet
    wake.type = 'button';
    wake.className = 'wake';
    wake.textContent = TEXTS.line;
    wake.hidden = true;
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
    card.append(line, wake, field, bar, busy, note, qr);
    shadow.append(style, card);
    // the page's own keys (Enter on its form) never see what is typed here
    card.addEventListener('keydown', (e) => e.stopPropagation());
    field.addEventListener('input', typedIn);
    qr.addEventListener('click', showQr);
    wake.addEventListener('click', wakeUp);
    parts = {shadow, line, wake, field, bar, fill, busy, note, qr};
    quiet = false;
    (document.body || document.documentElement).append(host);
    windowTimer = setInterval(askWindow, WINDOW_EVERY_MS);
    askWindow();
  }
  function hide() {
    closeField();
    if (windowTimer !== null) { clearInterval(windowTimer); windowTimer = null; }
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

  // ---- the line: plain text, a button only while the PC keeps quiet ----
  function setQuiet(on) {
    quiet = on && !fieldOpen && !running;
    if (!parts) return;
    const had = parts.shadow.activeElement === parts.wake;   // the card's shadow root is closed to the page
    parts.line.hidden = quiet;
    parts.wake.hidden = !quiet;      // hidden: no button, not focusable
    if (had && !quiet) parts.qr.focus();
  }
  function wakeUp(e) {
    if (!e.isTrusted || !quiet || running) return;
    setQuiet(false);
    chrome.runtime.sendMessage({type: 'phone-wake'}, () => void chrome.runtime.lastError);
  }

  // ---- the field ----
  // Asked once a second while our line stands (and no QR or sign-in runs); one question at a time.
  function askWindow() {
    if (windowAsking || !parts || heldId === null || released || running) return;
    windowAsking = true;
    chrome.runtime.sendMessage({type: 'phone-window'}, (a) => {
      void chrome.runtime.lastError;
      windowAsking = false;
      const s = a && a.show === true ? a.seconds_left : 0;
      if (Number.isInteger(s) && s > 0 && s <= FIELD_MOST) openField(s);
      else if (!running) closeField();
      setQuiet(!!a && a.quiet === true);
    });
  }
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
  async function step(body, ms) {
    const init = {method: body ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
                  headers: {Accept: 'application/json'}};
    if (body) {
      init.headers['Content-Type'] = 'application/json';
      const csrf = cookie('authentik_csrf');
      if (csrf) init.headers['X-authentik-CSRF'] = csrf;
      init.body = JSON.stringify(body);
    }
    let timer = null;
    if (ms && typeof AbortController === 'function') {
      const stop = new AbortController();
      init.signal = stop.signal;
      timer = setTimeout(() => stop.abort(), ms);
    }
    try {
      const answer = await fetch(location.origin + EXECUTOR, init);   // the flow's own address, never a query
      if (answer.status !== 200) return null;
      const parsed = await answer.json();
      return parsed && typeof parsed === 'object' ? parsed : null;
    } finally {
      if (timer !== null) clearTimeout(timer);
    }
  }
  // The sign-in service's own end of a session (its invalidation flow) in this browser: no half login stays behind.
  async function endHere() {
    let timer = null;
    const init = {method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
                  headers: {Accept: 'application/json'}};
    if (typeof AbortController === 'function') {
      const stop = new AbortController();
      init.signal = stop.signal;
      timer = setTimeout(() => stop.abort(), END_MS);
    }
    try {
      await fetch(location.origin + END_PATH, init);
    } catch (err) {
      /* nothing of it is written anywhere */
    } finally {
      if (timer !== null) clearTimeout(timer);
    }
  }
  // Who is signed in at the sign-in service in this browser now: 'someone', 'nobody' (401 or 403) or 'unknown' (also
  // when no whole answer came within ME_MS: the question is stopped then).
  async function whoIsIn() {
    let timer = null;
    let stop = null;
    if (typeof AbortController === 'function') stop = new AbortController();
    const late = new Promise((resolve) => {
      timer = setTimeout(() => { if (stop) stop.abort(); resolve('unknown'); }, ME_MS);
    });
    const asked = (async () => {
      try {
        const answer = await fetch(location.origin + ME_PATH, {method: 'GET', credentials: 'same-origin',
          cache: 'no-store', redirect: 'error', headers: {Accept: 'application/json'},
          signal: stop ? stop.signal : undefined});
        if (answer.status === 401 || answer.status === 403) return 'nobody';
        if (answer.status !== 200) return 'unknown';
        const me = await answer.json();
        const user = me && typeof me === 'object' ? me.user : null;
        return user && typeof user === 'object' && (user.pk || user.username) ? 'someone' : 'unknown';
      } catch (err) {
        return 'unknown';
      }
    })();
    try {
      return await Promise.race([asked, late]);
    } finally {
      clearTimeout(timer);
    }
  }
  function browserOf(challenge) {
    if (!challenge || challenge.component !== 'ak-stage-prompt' || !Array.isArray(challenge.fields)) return '';
    const f = challenge.fields.find((x) => x && x.field_key === 'browser');
    return f && typeof f.initial_value === 'string' && /^[0-9a-f]{32}$/.test(f.initial_value) ? f.initial_value : '';
  }
  async function signIn(characters) {
    running = true;
    closeField();
    setQuiet(false);
    parts.busy.hidden = false;
    parts.qr.hidden = true;
    let ok = false;
    let wrong = false;
    let unclear = false;              // the last step gave no readable answer: who is signed in is asked
    let before = 'unknown';           // who was signed in here just before the last step
    try {
      const browser = browserOf(await step(null));
      if (browser) {
        let a = await toHost({type: 'phone-typed', characters, browser}, NOTE_MS);
        for (let i = 0; a && a.wait === true && i < NOTE_MS / RESULT_EVERY_MS; i += 1) {
          await new Promise((resolve) => setTimeout(resolve, RESULT_EVERY_MS));
          a = await toHost({type: 'phone-result'}, RESULT_EVERY_MS * 3);
        }
        if (a && a.code === 'wrong_code') {
          wrong = true;
        } else if (a && typeof a.note === 'string' && a.note.length >= 1 && a.note.length <= 1000 &&
                   typeof a.number === 'string' && /^[0-9a-f]{16}$/.test(a.number)) {
          before = await whoIsIn();   // only "nobody" now lets "someone" after an unclear last step count
          let last = null;
          try {
            last = await step({component: 'ak-stage-prompt', browser, note: a.note, number: a.number}, POST_MS);
          } catch (err) {
            last = null;              // a time-out or a broken connection: nothing of it is written anywhere
          }
          ok = !!last && last.component === 'xak-flow-redirect';   // its "to" is not followed
          unclear = !last;
        }
      }
    } catch (err) {
      ok = false;   // nothing of it is written anywhere
    }
    if (unclear) {
      // the login stands, and nobody was signed in before it: on to the Desk. Anything else (nobody now, not known,
      // or somebody already before the last step, so not this one's login): no half login stays behind.
      if (before === 'nobody' && await whoIsIn() === 'someone') ok = true;
      else await endHere();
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
