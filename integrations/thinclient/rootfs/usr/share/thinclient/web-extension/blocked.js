// Our page for an address the Web window may not open, and the + tab's address box (owner, 27 December 2026: "can we
// allow user to add another tab like a regular browser and type the url. he gets blocked msg and build a 'ask admin to
// allow' button so that the address and any other info will be shared to admin"; "yes, build the + tab and ask admin
// button"). Drawn in a site's window (blocked.html, in place of Chromium's error page) and in the strip's page for a +
// tab that has no window of its own (tabs.js). Every text the person sees is in TEXTS, word for word the agreed table;
// everything else is put in as text, never as HTML.
// Written with AI assistance (Claude).
(() => {
  const TEXTS = {
    hint: 'Type or paste a website address',              // the box's hint (owner, 27 December 2026: "yes, those words are fine")
    ask: 'This site is not on our list. Why do you need it?',
    askButton: 'Ask admin to allow',
    cancel: 'Cancel',
    sent: 'Sent to your administrator.',
    never: 'This site is not allowed.',
    tooMany: 'You have asked for many sites today. Try again tomorrow, or talk to your administrator.',
    // The ask did not reach the administrator (no answer, nobody signed in to Work, a server error); the button can be
    // pressed again (owner, 27 December 2026: "yes, that text is fine").
    failed: 'Could not send. Nothing was sent. Please try again.',
    // What was typed in the + tab's box is not an address and does not go to the search (one of our own names, an IP
    // address, a mail address, another scheme; or DuckDuckGo is not on the list): under the box, which keeps what was
    // typed (owner, 27 December 2026: "go with c" agreed the text; "lets go with 'a'" added the search before it).
    notReadable: 'This is not a website address. Check it and try again.',
    // No answer within 20 seconds (the ask may have gone out): under the question, which stays with the reason kept;
    // Ask can be pressed again. "Back": our page when a website is behind the tab (owner, 27 December 2026, "go").
    unsure: 'No answer yet. It may have been sent. Ask again only if nobody answers.',
    back: 'Back',
  };
  // As the Desk does (p198/v4, askAnswer): `not_address` counts as never allowed ("This site is not allowed."), and
  // `allowed` (allowed meanwhile) opens the site in that tab, with no text.
  const REASON_MAX = 300;

  // P374: the never-allowed list covers the host and everything below it (sites.json "never").
  function never(url, list) {
    let host = '';
    try { host = new URL(url).hostname.toLowerCase(); } catch (e) { return false; }
    return (list || []).some((d) => host === d || host.endsWith('.' + d));
  }

  function el(tag, cls, text) {
    const x = document.createElement(tag);
    if (cls) x.className = cls;
    if (text !== undefined) x.textContent = text;
    return x;
  }

  function only(box, text) {
    box.replaceChildren(el('p', 'tcb-lead', text));
  }

  // The text for the ERP's answer, or '' when the page stays as it is.
  function textFor(answer) {
    const a = answer && typeof answer === 'object' ? answer : {};
    if (a.state === 'sent' || a.state === 'waiting') return TEXTS.sent;
    if (a.state === 'never') return TEXTS.never;
    if (a.error === 'too_many') return TEXTS.tooMany;
    if (a.error === 'not_address') return TEXTS.never;
    if (a.result === 'failed') return TEXTS.failed;
    if (a.result === 'unsure') return TEXTS.unsure;
    return '';           // 'unknown' (the ERP has no such call yet, or refused the ticket), 'no_reason': as it was
  }

  // info: {url, from, never: [hosts]}; hooks: {send(msg, cb), cancel(), open(url), back()}: "Back" only with a website
  // behind the tab (info.from and hooks.back).
  function draw(box, info, hooks) {
    box.replaceChildren();
    if (never(info.url, info.never)) { only(box, TEXTS.never); return; }
    const lead = el('p', 'tcb-lead', TEXTS.ask);
    lead.id = 'tcb-lead';
    const address = el('p', 'tcb-address', info.url);
    const why = el('textarea', 'tcb-why');
    why.rows = 3;
    why.maxLength = REASON_MAX;
    why.setAttribute('aria-labelledby', 'tcb-lead');
    const acts = el('div', 'tcb-acts');
    const go = el('button', 'tcb-main', TEXTS.askButton);
    go.type = 'button';
    go.disabled = true;
    const cancel = el('button', '', TEXTS.cancel);
    cancel.type = 'button';
    acts.append(go, cancel);
    if (info.from && hooks.back) {
      const back = el('button', '', TEXTS.back);
      back.type = 'button';
      back.addEventListener('click', () => hooks.back());
      acts.append(back);
    }
    const note = el('p', 'tcb-note');      // "Could not send. Nothing was sent. Please try again." (the question stays)
    note.setAttribute('role', 'status');
    note.hidden = true;
    box.append(lead, address, why, acts, note);
    why.addEventListener('input', () => { go.disabled = !why.value.trim(); });
    cancel.addEventListener('click', () => hooks.cancel());
    go.addEventListener('click', () => {
      go.disabled = cancel.disabled = why.disabled = true;
      note.hidden = true;
      hooks.send({cmd: 'ask', url: info.url, from: info.from || '', reason: why.value.trim().slice(0, REASON_MAX)},
        (answer) => {
          if (answer && answer.state === 'allowed') { hooks.open(info.url); return; }   // allowed meanwhile: open it
          const text = textFor(answer);
          if (text && text !== TEXTS.failed && text !== TEXTS.unsure) { only(box, text); return; }
          // failed (certain nothing was kept) or unsure (no answer in 20 seconds): its sentence under the question;
          // unknown: none. The question stands again with the reason kept, and Ask can be pressed again.
          note.textContent = text;
          note.hidden = !text;
          cancel.disabled = why.disabled = false;
          go.disabled = !why.value.trim();
        });
    });
    setTimeout(() => why.focus(), 0);
  }

  // The + tab's box: Enter hands the text to `go(text, reply)`; reply {ok: false}: TEXTS.notReadable under the box, which
  // keeps what was typed.
  function drawBox(box, text, go) {
    box.replaceChildren();
    const input = el('input', 'tcb-box');
    input.type = 'text';
    input.placeholder = TEXTS.hint;
    input.setAttribute('aria-label', TEXTS.hint);
    input.autocomplete = 'off';
    input.spellcheck = false;
    input.maxLength = 2000;
    input.value = text || '';
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && input.value.trim()) {
        e.preventDefault();
        go(input.value, (reply) => {
          note.textContent = reply && reply.ok === false ? TEXTS.notReadable : '';
          note.hidden = !note.textContent;
        });
      }
    });
    const note = el('p', 'tcb-note');
    note.hidden = true;
    box.append(input, note);
    setTimeout(() => input.focus(), 0);
  }

  globalThis.tcBlocked = {TEXTS, never, textFor, draw, drawBox};

  // blocked.html in a site's window: the address and the page it came from are in the page's fragment.
  const page = document.getElementById('tcb-page');
  if (!page) return;
  const q = new URLSearchParams(location.hash.slice(1));
  const url = q.get('u') || '';
  const send = (msg, cb) => chrome.runtime.sendMessage(msg, (a) => { void chrome.runtime.lastError; cb && cb(a); });
  const cancel = () => { if (history.length > 1) history.back(); else send({cmd: 'blocked-cancel'}); };
  const open = (address) => { if (/^https?:\/\//.test(address)) location.replace(address); };
  fetch(chrome.runtime.getURL('sites.json'), {cache: 'no-store'}).then((r) => r.json()).catch(() => ({}))
    .then((cfg) => draw(page, {url, from: q.get('f') || '', never: (cfg && cfg.never) || []},
      {send, cancel, open, back: () => send({cmd: 'blocked-back'})}));
})();
