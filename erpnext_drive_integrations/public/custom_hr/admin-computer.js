// Admin work on a computer (P364): read the settings and the people, start one change, show its code. Nothing here saves
// a setting: only the same person's key phone does. The server checks every call again. What it sends is written as text,
// never as HTML; nothing is kept in the browser's storage.
(function () {
  'use strict';
  const BASE = '/api/method/erpnext_drive_integrations.custom_hr.api.computer_';
  const SIGN_IN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'; // asks for the passkey again
  const HIDE_MS = 5 * 60 * 1000, ASK_MS = 4000, ANSWER_MS = 15000;
  const CLOSED = ['computer_only', 'not_allowed', 'sign_in_again']; // refusals every call would get
  // The agreed sentences (owner, 22 and 25 December 2026). The refusals' own sentences come from the server.
  const SAY = {
    ownerOnly: 'Only the owner can change this security setting.',
    notHere: 'Security settings cannot be changed from a computer. Change it on your key phone.',
    same: 'This is the value now. Change it first.',
    reason: 'Write why, in at least 5 characters.',
    code: 'Nothing is saved yet. Open the app on your key phone, go to Admin, tap Confirm a change from the computer, and scan this code.',
    cancelled: 'Cancelled. Nothing was changed.',
    expired: 'The time is over. Nothing was changed.',
    replaced: 'You started another change, so this one was cancelled. Nothing was changed here.',
    stale: 'It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again.',
    not_me: 'This change was stopped on your phone. Nothing was changed.',
    offline: 'No connection. Look on your phone to see if it was saved. This page looks again by itself.',
    hidden: 'Hidden, because nobody used this page for 5 minutes.',
    noAnswer: 'No answer. Nothing was changed. Try again.',
    mayBeSaved: 'The company system could not answer just now. Try again later.',
  };
  // The settings pages by the names the phone app gives them.
  const TITLES = {app: 'Phone app', face: 'Face check', signup: 'Phone sign-up', approvals: 'Who approves what',
    exceptions: 'Attendance problems', crash: 'Crash reports', notifications: 'Reminders and notices'};

  const main = document.getElementById('ac-main');
  const note = document.getElementById('ac-say');
  const tabs = document.getElementById('ac-tabs');
  let view = '', turn = 0;       // what is shown; `turn` counts the screens, so a late answer never draws over a newer one
  let tab = 'settings', page = '', pages = [];
  const choose = document.getElementById('ac-look');
  let asked = fromAddress();      // the setting the admin console opened this page for, until the settings are read
  let change = null;             // the one started change: its ID, its code and what was typed
  let sending = false, asking = false, askAt = 0, used = Date.now();
  // Not 0: a change whose code was shown may be saved by the phone until this time, or was saved. Without an answer the page
  // must not say "Nothing was changed" then. Reading and starting save nothing: a start whose answer is lost has a code nobody
  // saw. A page that was loaded again, came back or cannot tell forgets the change it left, so it counts for the longest time a
  // code can work (10 minutes). Only a new visit starts without a doubt: another visit's change is not known to it.
  let unsure = performance.getEntriesByType('navigation')[0]?.type !== 'navigate' ? Date.now() + 10 * 60 * 1000 : 0;

  // ---------- small helpers ----------
  /** '#page/key/value/look' of the address (admin console), each part encoded; no value: the present one; an empty one: the
      default; the look is the one chosen there. It is only what a form is filled in with. Taken out of the address, so a reload does not fill it in again. */
  function fromAddress() {
    const parts = location.hash.slice(1).split('/');
    if (location.hash) history.replaceState(null, '', location.pathname + location.search);
    const look = parts.length === 4 && ['light', 'dark', 'outdoor'].includes(parts[3]) ? parts.pop() : '';
    if (parts.length < 2 || parts.length > 3) return null;
    try {
      const [name, key, value] = parts.map(decodeURIComponent);
      if (choose && look) choose.value = look;
      return {page: name, key, value};
    } catch (e) { return null; } // a broken escape: the ordinary list
  }
  function el(tag, props, ...children) {
    const node = Object.assign(document.createElement(tag), props);
    node.append(...children.filter((child) => child !== null));
    return node;
  }
  function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
    svg.setAttribute('class', 'ac-icon');
    svg.setAttribute('aria-hidden', 'true');
    use.setAttribute('href', '#ac-i-' + name);
    svg.append(use);
    return svg;
  }
  const line = (name, text, tone) => el('p', {className: 'ac-line ' + (tone || '')}, icon(name), el('span', {textContent: text}));
  const button = (text, onclick, className) => el('button', {type: 'button', textContent: text, onclick, className: className || ''});
  function say(text, name, tone) { // read aloud by screen readers when it changes, so the same words are not set twice
    if (note.textContent !== (text || '')) note.replaceChildren(...(text ? [line(name, text, tone)] : []));
  }
  const asText = (value) => (Array.isArray(value) ? value.join('\n') : String(value ?? '')).trim();
  const oneLine = (text) => text.split('\n').map((part) => part.trim()).filter(Boolean).join(', ');
  // As the phone says a value: "Default (7)" when nothing is stored.
  const words = (item, value) => oneLine(value) || (item.default ? 'Default (' + oneLine(item.default) + ')' : 'Not set');

  async function call(method, args, post) {
    const options = {credentials: 'same-origin', cache: 'no-store', headers: {Accept: 'application/json'},
      signal: AbortSignal.timeout(ANSWER_MS)};
    let url = BASE + method;
    if (post) {
      options.method = 'POST';
      options.headers['Content-Type'] = 'application/json';
      options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;
      options.body = JSON.stringify(args);
    } else url += '?' + new URLSearchParams(args);
    let data = null, ok = false;
    try {
      const answer = await fetch(url, options);
      ok = answer.ok;
      data = await answer.json();
    } catch (e) { /* no connection, no answer in time, or not our server's answer */ }
    if (ok && data && data.message) return data.message;
    const refused = new Error(unsure ? SAY.mayBeSaved : SAY.noAnswer);
    refused.code = data && data.code;
    try { refused.message = JSON.parse(JSON.parse(data._server_messages)[0]).message || refused.message; } catch (e) { /* keep */ }
    throw refused;
  }

  // ---------- screens ----------
  function draw(name, heading, ...children) {
    view = name;
    tabs.hidden = name !== 'list';
    const title = heading ? el('h2', {textContent: heading, tabIndex: -1}) : null;
    main.replaceChildren(...[title, ...children].filter(Boolean));
    if (title) title.focus();
    window.scrollTo(0, 0);
    turn += 1;
    return turn;
  }

  /** A refusal. One every call would get closes the page's lists; else the lists can be read again. */
  function failed(error) {
    const closed = CLOSED.includes(error.code);
    change = null;
    pages = [];
    draw('end', '', error.code === 'sign_in_again'
      ? el('a', {className: 'ac-button ac-main', href: SIGN_IN, target: '_top', textContent: 'Sign in'})
      : closed ? null : button('Read again', load, 'ac-main'));
    say(error.message, 'bad', 'ac-bad');
  }

  async function load() {
    change = null;
    for (const name of ['settings', 'people']) document.getElementById('ac-' + name).setAttribute('aria-pressed', String(name === tab));
    const now = draw('list', ''), asked = Date.now();
    say(tab === 'settings' ? 'Reading the settings.' : 'Reading the people.', 'wait');
    try {
      const found = await call('list', {list_name: tab});
      if (now !== turn) return;
      if (tab === 'settings' && asked >= unsure) unsure = 0; // over, and its end is in what was just read
      say('');
      if (tab === 'settings') settings(found.pages);
      else people(found);
    } catch (error) { if (now === turn) failed(error); }
  }

  function settings(found) {
    pages = found.map((each) => ({page: each.page, items: each.items.map((item) => Object.assign({}, item, {
      page: each.page, list: Array.isArray(item.default), value: asText(item.value), default: asText(item.default)}))}));
    const {page: at, key, value} = asked || {};
    asked = null;
    if (pages.some((each) => each.page === at)) page = at;
    if (!pages.some((each) => each.page === page)) page = pages.length ? pages[0].page : '';
    const out = el('div', {});
    const choose = el('select', {onchange: () => { page = choose.value; show(); }},
      ...pages.map((each) => el('option', {value: each.page, textContent: TITLES[each.page] || each.page, selected: each.page === page})));
    function show() {
      const items = (pages.find((each) => each.page === page) || {items: []}).items;
      out.replaceChildren(...(items.some((item) => !item.may_change) ? [line('lock', SAY.notHere)] : []),
        el('ul', {className: 'ac-cards'}, ...items.map(card)));
    }
    main.replaceChildren(el('label', {}, 'Settings page', choose), out);
    show();
    const item = (pages.find((each) => each.page === at) || {items: []}).items.find((each) => each.key === key);
    if (item && item.may_change) form(item, value);
    else if (item) say(SAY.ownerOnly, 'lock');
  }

  const limits = (item) => [item.range ? el('p', {className: 'ac-soft', textContent: 'Allowed: ' + item.range}) : null,
    item.default ? el('p', {className: 'ac-soft', textContent: 'Default: ' + oneLine(item.default)}) : null];

  function card(item) {
    const open = item.may_change ? button('Change', () => form(item)) : null;
    if (open) open.setAttribute('aria-label', 'Change ' + item.label);
    return el('li', {}, el('h2', {textContent: item.label}), el('p', {className: 'ac-value', textContent: words(item, item.value)}),
      ...limits(item), open || line('lock', SAY.ownerOnly, 'ac-soft'));
  }

  function people(first) {
    const out = el('div', {});
    const search = el('input', {type: 'search', maxLength: 100, autocomplete: 'off'});
    function show(found) {
      out.replaceChildren(
        ...(found.count >= found.limit ? [el('p', {textContent: 'Only the first ' + found.limit + ' are shown. Search by name to find someone.'})] : []),
        ...(found.items.length ? [] : [el('p', {textContent: 'Nobody found.'})]),
        el('ul', {className: 'ac-cards'}, ...found.items.map((person) => el('li', {},
          el('h2', {textContent: person.full_name || 'Name not known'}), // never the sign-in name, as on the phone
          el('p', {textContent: (person.roles.length ? 'Roles: ' + person.roles.join(', ') : 'No roles') + (person.own ? '. This is you' : '')}),
          person.enabled ? line('ok', 'Company system access on', 'ac-ok') : line('stop', 'Company system access off')))));
    }
    main.replaceChildren(el('form', {onsubmit: async (event) => {
      event.preventDefault();
      turn += 1; // a slower answer to an earlier search is dropped
      const now = turn;
      try {
        const found = await call('list', {list_name: 'people', search: search.value});
        if (now === turn) show(found);
      } catch (error) { if (now === turn) failed(error); }
    }}, el('label', {}, 'Search by name', search), el('button', {textContent: 'Search'})), out);
    show(first);
  }

  // Asked by the Desk before signing out: is something here not saved yet? (session.js asks it)
  let draft = null;
  window.cloudUnsaved = () => Boolean(draft && draft());

  /** `filled`: the value to begin with, when the admin console sent one. */
  function form(item, filled = item.value) {
    const value = el(item.list ? 'textarea' : 'input', {value: filled, maxLength: 4000, autocomplete: 'off', rows: 5});
    const reason = el('textarea', {maxLength: 1000, rows: 3});
    draft = () => view === 'form' && (asText(value.value) !== item.value || reason.value.trim() !== '');
    const all = el('fieldset', {},
      el('label', {}, item.list ? 'New value (one per line)' : 'New value', value),
      item.default ? el('p', {className: 'ac-soft', textContent: 'Leave it empty to use the default.'}) : null,
      el('label', {}, 'Reason (5 to 1,000 characters)', reason),
      el('div', {className: 'ac-row'}, el('button', {className: 'ac-main', textContent: 'Show the code'}), button('Back', load)));
    say('');
    draw('form', item.label, el('p', {className: 'ac-value', textContent: 'Now: ' + words(item, item.value)}), ...limits(item),
      el('form', {onsubmit: async (event) => {
        event.preventDefault();
        if (asText(value.value) === item.value) { say(SAY.same, 'bad', 'ac-bad'); value.focus(); return; }
        if ([...reason.value.trim()].length < 5) { say(SAY.reason, 'bad', 'ac-bad'); reason.focus(); return; }
        all.disabled = true;
        await start({item, before: item.value, value: asText(value.value), reason: reason.value.trim()});
        all.disabled = false;
      }}, all));
  }

  // ---------- the one started change ----------
  async function start(wanted) {
    if (sending) return;
    sending = true;
    const now = turn, item = wanted.item;
    try {
      const made = await call('change_start', {page: item.page, key: item.key, value: wanted.value, reason: wanted.reason}, true);
      if (now !== turn) return;
      if (made.before !== wanted.before) { // changed since this page read it: the admin decides again
        call('change_cancel', {change: made.change}, true).catch(() => {}); // else it runs out; its code was never shown
        ended('stale', wanted);
        return;
      }
      change = Object.assign({}, wanted, {id: made.change, qr: made.qr, shownReason: made.reason, after: made.value,
        until: Date.now() + made.expires_in_s * 1000});
      unsure = change.until;
      code();
    } catch (error) {
      if (now !== turn) return;
      if (CLOSED.includes(error.code)) failed(error);
      else say(error.message, 'bad', 'ac-bad'); // what was typed stays
    } finally { sending = false; }
  }

  function code() {
    const box = (title, text) => el('div', {className: 'ac-box'}, el('p', {className: 'ac-soft', textContent: title}),
      el('p', {className: 'ac-value', textContent: text}));
    say('');
    draw('code', change.item.label,
      el('div', {className: 'ac-two'}, box('Now', words(change.item, change.before)), box('After', words(change.item, change.after))),
      el('p', {textContent: 'Reason: ' + change.shownReason}),
      el('p', {className: 'ac-line'}, icon('wait'), el('span', {}, SAY.code + ' ', el('strong', {id: 'ac-left'}))),
      // A picture, so nothing in the drawing can run.
      el('img', {className: 'ac-qr', alt: 'Code for your key phone', src: 'data:image/svg+xml,' + encodeURIComponent(change.qr)}),
      el('div', {className: 'ac-row'}, button('Cancel', cancel)));
    askAt = Date.now() + ASK_MS;
    left();
  }

  function left() {
    const seconds = Math.max(0, Math.ceil((change.until - Date.now()) / 1000));
    document.getElementById('ac-left').textContent = 'Time left: ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
  }

  /** The state by the server: the only thing that ends a change here. */
  async function ask(method, post) {
    const now = turn;
    asking = true;
    try {
      const found = await call(method, {change: change.id}, post);
      if (now !== turn) return;
      say('');
      if (found.state === 'waiting') return;
      const old = Object.assign(change, {after: found.value});
      const why = found.state === 'cancelled' ? found.because : found.state;
      if (why === 'expired' && await changedMeanwhile(old) && now === turn) ended('stale', old);
      else if (now === turn) ended(why, old);
    } catch (error) {
      if (now !== turn) return;
      if (error.code && error.code !== 'in_progress') failed(error);
      else say(SAY.offline, 'bad', 'ac-bad');
    } finally {
      asking = false;
      askAt = Date.now() + ASK_MS;
    }
  }
  const cancel = () => ask('change_cancel', true);

  /** A code that ran out because the setting has another value now: the phone refused it, and the page says why. */
  async function changedMeanwhile(old) {
    try {
      const found = (await call('list', {list_name: 'settings', page: old.item.page})).pages[0].items;
      return asText(found.find((item) => item.key === old.item.key).value) !== old.before;
    } catch (error) { return false; }
  }

  function ended(why, old) {
    change = null;
    // Refused or cancelled is the server's word that nothing was saved. One that ran out may still be saved by the phone's last second.
    unsure = why === 'done' ? Date.now() : why === 'expired' ? Date.now() + 60 * 1000 : 0;
    const back = button(why === 'stale' ? 'Read again' : 'Back', load, why === 'expired' ? '' : 'ac-main');
    draw('ended', old.item.label, el('div', {className: 'ac-row'},
      why === 'expired' ? button('Show a new code', () => start(old), 'ac-main') : null, back));
    if (why === 'done') say(`Saved. ${old.item.label}: ${words(old.item, old.before)} -> ${words(old.item, old.after)}.`, 'ok', 'ac-ok');
    else say(SAY[why] || SAY.cancelled, why === 'cancelled' ? 'stop' : 'bad', why === 'cancelled' ? '' : 'ac-bad');
  }

  // ---------- hidden when nobody uses the page ----------
  function hide() {
    pages = [];
    if (view !== 'code') change = null; // a waiting change goes on; its code is drawn again
    draw('hidden', '', button('Show again', () => {
      say('');
      if (change) { code(); askAt = 0; } else load();
    }, 'ac-main'));
    say(SAY.hidden, 'lock');
  }
  function tick() {
    if (!['hidden', 'end'].includes(view) && Date.now() - used >= HIDE_MS) hide();
    if (view !== 'code') return;
    left();
    if (Date.now() >= askAt && !asking) ask('change_status');
  }
  // The page may have slept with the computer: look first, then count this as use.
  const use = () => { tick(); used = Date.now(); };
  for (const kind of ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart']) addEventListener(kind, use, {passive: true, capture: true});
  document.addEventListener('visibilitychange', tick);

  for (const name of ['settings', 'people']) document.getElementById('ac-' + name).onclick = () => { tab = name; asked = null; load(); };
  document.getElementById('ac-again').onclick = load;
  const back = document.getElementById('ac-console'); // only for somebody who came from the console: its own check may refuse others
  if (back) back.hidden = !asked;
  if (choose) {
    choose.onchange = () => { if (choose.value) document.documentElement.setAttribute('data-look', choose.value); else document.documentElement.removeAttribute('data-look'); };
    choose.onchange();
  }
  load();
  setInterval(tick, 1000);
}());
