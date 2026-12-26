// Updates of the Windows client (P198): what is out, and the start of an approval. Nothing here changes anything: only a key
// phone does, and the server checks every call again. What it sends is written as text, never as HTML; nothing is kept in
// the browser's storage. No window is opened and no dialog of the browser is used. Written with AI assistance (Claude).
(function () {
  'use strict';
  const UPDATES = '/api/method/erpnext_drive_integrations.desktop_updates.api.';
  const CHANGES = '/api/method/erpnext_drive_integrations.custom_hr.api.computer_';
  const SIGN_IN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'; // asks for the passkey again
  const PRODUCT = 'windows', ASK_MS = 4000, ANSWER_MS = 15000;
  const LAST_SECOND_MS = 15000; // an approval sent in the code's last second may still be on its way
  const CLOSED = ['computer_only', 'not_allowed', 'sign_in_again', 'admin_paused', 'account_disabled']; // every call would get them
  // The agreed sentences (owner, 26 December 2026).
  const SAY = {
    out: (version) => `All approved. Version ${version} is out.`,
    ready: (version, code) => [`Version ${version} is ready. Code: `, code,
      '. Compare it with the code on the build\'s page on GitHub. If they differ, do not approve.'],
    waiting: 'Open the request on your phone and approve it with your fingerprint.',
    approved: (version) => `Version ${version} is approved. PCs get it at their next check.`,
    ending: (version, day) => `Approve version ${version} again before ${day}. After that, PCs stop getting updates.`,
    notTrusted: 'Your phone cannot approve updates yet. Ask an administrator whose phone can.',
    addName: (name) => `Add ${name}'s phone?`,
    add: 'Call them first and compare the code on their phone.',
    pause: (name) => `Pause ${name} on all PCs? People have to stop working in it.`,
    failed: 'It did not work. Nothing was changed. Try again.',
    // Agreed for other pages and used here where the table above has no word.
    paused: (name) => `${name} is paused for a security update. Use your phone for now.`, // the program's own page, 25 December
    scan: 'Nothing is saved yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan this code.', // /admin-computer
    offline: 'No connection. Look on your phone to see if it was saved. This page looks again by itself.', // /admin-computer
    reason: 'Write why, in at least 5 characters.', // /admin-computer
    noPhones: 'No phone counts for updates yet. The owner adds the first one.', // the server's refusal `phones_missing`
  };

  const main = document.getElementById('ac-main');
  const note = document.getElementById('ac-say');
  let view = '', turn = 0;       // `turn` counts the screens, so a late answer never draws over a newer one
  let seen = null;               // the last overview
  let wanted = null;             // what was asked for: {method, args, version, code, mark}
  let change = null;             // the request that waits for the phone: its ID and its end
  let asking = false, sending = false, askAt = 0;
  let asked = [], reasons = [];  // the reason fields of the screen being made, and of the one that is shown

  // ---------- small helpers ----------
  function el(tag, props, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null));
    return node;
  }
  const button = (text, onclick, className) => el('button', {type: 'button', textContent: text, onclick, className: className || ''});
  const list = (...cards) => el('ul', {className: 'ac-cards'}, ...cards.map((card) => el('li', {}, card)));
  const row = (...buttons) => el('div', {className: 'ac-row'}, ...buttons);
  function say(text) { // read aloud by screen readers when it changes, so the same words are not set twice
    if (note.textContent !== (text || '')) note.replaceChildren(...(text ? [el('p', {className: 'ac-line ac-bad', textContent: text})] : []));
  }
  const day = (moment) => new Date(moment).toLocaleDateString('en-GB', {day: 'numeric', month: 'long'});
  function newer(one, other) { // versions as the server compares them: number by number
    const [a, b] = [one, other].map((version) => version.split('.').map(Number));
    for (let i = 0; i < Math.max(a.length, b.length); i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0);
    return false;
  }

  /** The answer, or an error: `code` when the server refused, so nothing was changed; `lost` when nobody knows. */
  async function call(url, args, post) {
    const options = {credentials: 'same-origin', cache: 'no-store', headers: {Accept: 'application/json'},
      signal: AbortSignal.timeout(ANSWER_MS)};
    if (post) {
      options.method = 'POST';
      options.headers['Content-Type'] = 'application/json';
      options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;
      options.body = JSON.stringify(args);
    } else url += '?' + new URLSearchParams(args);
    let data = null, status = 0;
    try {
      const answer = await fetch(url, options);
      status = answer.status;
      data = await answer.json();
    } catch (e) { /* no connection, no answer in time, or not our server's answer */ }
    if (status === 200 && data && data.message) return data.message;
    const refused = new Error('');
    refused.code = (data && data.code) || (status === 401 && data ? 'sign_in_again' : '');
    refused.lost = !refused.code;
    try { refused.message = JSON.parse(JSON.parse(data._server_messages)[0]).message || ''; } catch (e) { /* none */ }
    throw refused;
  }

  // ---------- screens ----------
  function draw(name, ...children) {
    view = name;
    turn += 1;
    [reasons, asked] = [asked, []];
    say('');
    main.replaceChildren(...children.filter((child) => child !== null));
    window.scrollTo(0, 0);
    return turn;
  }
  /** One sentence of the table and its buttons. */
  function screen(name, text, ...rest) {
    const first = el('p', {className: 'ac-value', textContent: text, tabIndex: -1});
    draw(name, first, ...rest);
    first.focus();
  }

  /** A refusal that every call would get: the server's own sentence, and the way to sign in when that helps. */
  function closed(error) {
    change = wanted = seen = null;
    draw('closed', error.code === 'sign_in_again'
      ? row(el('a', {className: 'ac-button ac-main', href: SIGN_IN, target: '_top', textContent: 'Sign in'})) : null);
    say(error.message);
  }

  async function load() {
    change = wanted = null;
    draw('read');
    await read(() => show());
  }

  /** Read how things are. Without an answer nothing is said about it; `tick` looks again until there is one. */
  async function read(then) {
    const now = turn;
    asking = true;
    try {
      const found = await call(UPDATES + 'overview', {product: PRODUCT});
      if (now !== turn) return;
      seen = found;
      then();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) closed(error);
      else say(SAY.offline);
    } finally {
      asking = false;
      askAt = Date.now() + ASK_MS;
    }
  }

  function show() {
    const {out, name, others} = seen;
    const next = seen.releases.filter((each) => each.known && (!out || newer(each.version, out.version)))
      .reduce((best, each) => (best && !newer(each.version, best.version) ? best : each), null);
    const cards = [], forms = [];
    if (!seen.config) cards.push(el('p', {className: 'ac-value', textContent: SAY.noPhones}));
    if (out && out.paused) cards.push(el('p', {className: 'ac-value', textContent: SAY.paused(name)}));
    if (next) forms.push(ready(next.version, next.code, {version: next.version}));
    // PCs take this list no more (its phone was removed, or its days are over), so it needs an approval like a new one.
    else if (out && (out.phone_removed || out.over)) forms.push(ready(out.version, out.code, same()));
    if (out && out.ending && !out.phone_removed) {
      forms.push(ask([SAY.ending(out.version, day(out.expires))], {method: 'start_release', args: same(), version: out.version}));
    }
    if (forms.length) cards.push(list(...forms));
    if (out && !cards.length) {
      cards.push(el('p', {className: 'ac-value', textContent: SAY.out(out.version)}), row(button('Pause', pause)));
    }
    if (seen.config && others.length) cards.push(row(...others.map((each) => button(SAY.addName(each.name), () => add(each)))));
    draw('main', ...cards);
  }
  /** The version that is out once more: a pause and a last day of older versions stay as they are. */
  const same = () => Object.assign({version: seen.out.version, paused: seen.out.paused ? 1 : 0},
    seen.out.too_old_after ? {too_old_after: seen.out.too_old_after} : {});

  function ready(version, code, args) {
    const [before, shown, after] = SAY.ready(version, code);
    return ask([before, el('strong', {textContent: shown}), after], {method: 'start_release', args, version});
  }
  function pause() {
    const args = Object.assign(same(), {paused: 1});
    draw('ask', list(ask([SAY.pause(seen.name)], {method: 'start_release', args, version: args.version}, true)));
  }
  function add(person) {
    draw('ask', list(ask([SAY.addName(person.name) + ' ' + SAY.add], {method: 'start_phones', args: {add: person.user}, code: person.code},
      true, el('p', {className: 'ac-value', textContent: person.code}))));
  }

  /** A question of the table: its sentence, the reason the server asks for, and its buttons. */
  function ask(text, what, cancel, more = null) {
    const reason = el('textarea', {maxLength: 1000, rows: 2, autocomplete: 'off'});
    asked.push(reason);
    const all = el('fieldset', {}, el('label', {}, 'Reason (5 to 1,000 characters)', reason),
      row(el('button', {className: 'ac-main', textContent: 'Approve on my phone'}), cancel ? button('Cancel', load) : null));
    return el('form', {onsubmit: async (event) => {
      event.preventDefault();
      if ([...reason.value.trim()].length < 5) { say(SAY.reason); reason.focus(); return; }
      all.disabled = true;
      await start(Object.assign({}, what, {args: Object.assign({}, what.args, {reason: reason.value.trim()})}));
      all.disabled = false;
    }}, el('p', {className: 'ac-value'}, ...text), more, all);
  }

  // Asked by the Desk before signing out: is something here not sent yet? (session.js asks it)
  window.cloudUnsaved = () => reasons.some((reason) => reason.value.trim() !== '');

  // ---------- one request to the phone ----------
  /** What an approval changes: when these are the same as before, nothing was changed. */
  const mark = () => JSON.stringify([seen.out && seen.out.issued, seen.phones.map((phone) => phone.code)]);

  async function start(what) {
    if (sending) return;
    sending = true;
    const now = turn;
    wanted = Object.assign({}, what, {mark: mark()});
    try {
      const made = await call(UPDATES + what.method, Object.assign({product: PRODUCT}, what.args), true);
      if (now !== turn) return;
      change = {id: made.change, qr: made.qr, until: Date.now() + made.expires_in_s * 1000};
      waiting();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) closed(error);
      else if (error.code === 'phone_not_trusted') screen('end', SAY.notTrusted, row(button('Close', load, 'ac-main')));
      else if (error.code === 'text_not_allowed' && view !== 'end') say(error.message); // hidden characters: what was typed stays
      else if (error.lost) settle();
      else failed();
    } finally { sending = false; }
  }

  function waiting() {
    screen('waiting', SAY.waiting,
      // A picture, so nothing in the drawing can run.
      el('img', {className: 'ac-qr', alt: 'Code for your key phone', src: 'data:image/svg+xml,' + encodeURIComponent(change.qr)}),
      el('p', {}, SAY.scan + ' ', el('strong', {id: 'ac-left'})), row(button('Cancel', () => look('change_cancel', true))));
    askAt = Date.now() + ASK_MS;
    left();
  }
  function left() {
    const seconds = Math.max(0, Math.ceil((change.until - Date.now()) / 1000));
    document.getElementById('ac-left').textContent = 'Time left: ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
  }

  /** The request's state by the server. */
  async function look(method, post) {
    const now = turn;
    asking = true;
    try {
      const found = await call(CHANGES + method, {change: change.id}, post);
      if (now !== turn) return;
      say('');
      if (found.state === 'waiting' || (found.state === 'expired' && Date.now() < change.until + LAST_SECOND_MS)) return;
      if (found.state === 'done') approved();
      else if (found.because === 'cancelled') load();
      else settle();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) closed(error);
      else if (error.lost || error.code === 'in_progress') say(SAY.offline);
      else settle();
    } finally {
      asking = false;
      askAt = Date.now() + ASK_MS;
    }
  }

  function approved() {
    if (wanted.method === 'start_phones' || wanted.args.paused) { load(); return; } // no sentence of the table is about these
    screen('end', SAY.approved(wanted.version), row(button('Close', load, 'ac-main')));
  }
  function failed() {
    const again = wanted;
    screen('end', SAY.failed, row(button('Try again', () => start(again), 'ac-main'), button('Close', load)));
  }

  /** It did not end with a clear answer: see how things are before saying anything. */
  function settle() {
    draw('settle');
    return read(judge);
  }
  function judge() {
    const {out, phones} = seen;
    if (mark() === wanted.mark) failed();
    else if (wanted.code ? phones.some((phone) => phone.code === wanted.code)
      : out && out.version === wanted.version && out.paused === Boolean(wanted.args.paused)) approved();
    else show(); // somebody changed something else meanwhile: what holds now
  }

  function tick() {
    if (view === 'waiting') left();
    if (asking || Date.now() < askAt) return;
    if (view === 'waiting') look('change_status');
    else if (view === 'read') read(show);
    else if (view === 'settle') read(judge);
  }
  document.addEventListener('visibilitychange', tick);
  load();
  setInterval(tick, 1000);
}());
