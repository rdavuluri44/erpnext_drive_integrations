// The admin console's shell (/admin-console): the views, the way between them, the server calls and the small parts every
// view draws with. It reads only; nothing here saves anything. What the server sends is written as text, never as HTML,
// and nothing is kept in the browser's storage.
//
// A view: AdminConsole.register('settings', {title: 'Settings', open(box, parts) {...}})
//   open(box, parts)   draws into `box`, an empty element, new each time; `parts` is the route after the name
//                      ('#/settings/app/late_after' -> ['app', 'late_after']). It may return a function called on leaving.
//   change(box, parts) optional: called in place of open() when only the parts changed, so a list keeps its place.
//   nav                optional: a shorter word for the bar at the top; false = not in the bar.
// Hash routes only, so the browser's back button works. In a view: `/` goes to its input[type=search]; Up and Down go
// through its visible .ac-row links and buttons; Esc goes from an item to its list. After 5 minutes without use the view
// is taken off the screen and opened again on request.
//
// Classes of console.css for every view: .ac-split[data-open] > .ac-list + .ac-detail (40/60 from 840 px; below that only
// the list, or only the detail while data-open is there), .ac-back (shown only below 840 px), .ac-card, .ac-row (a row of a
// card; aria-current="true" = chosen), .ac-row-text, .ac-pill (+ .ac-ok .ac-warn .ac-bad), .ac-line, .ac-soft, .ac-value,
// .ac-button, .ac-main (the one main action), .ac-search, .ac-buttons.
(function () {
  'use strict';
  const SIGN_IN = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'; // asks for the passkey again
  const HIDE_MS = 5 * 60 * 1000, ANSWER_MS = 15000, AGAIN_MS = 10000;
  const CLOSED = ['computer_only', 'not_allowed', 'sign_in_again'];  // refusals that asking again does not change
  const SAY = {
    reading: 'Reading…',
    failed: 'Could not be read',
    refused: 'Only the admin can do this.',
    offline: 'No connection. Try again when you have signal.',
    noAnswer: 'The company system could not answer just now. Try again later.',
    busy: 'The company system is busy. This page tries again by itself every 10 seconds. You need not do anything.', // state() does, after AGAIN_MS
    hidden: 'Hidden, because nobody used this page for 5 minutes.',
    unknown: 'This page does not exist. Here is the start.',
  };
  const KINDS = {reading: ['clock', ''], empty: ['check', 'ac-ok'], refused: ['lock', 'ac-bad'], offline: ['offline', 'ac-warn'],
    failed: ['warning', 'ac-warn'], busy: ['clock', 'ac-warn']};
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

  const views = new Map();
  let now = null;                       // {name, box, leave}: the view on the screen
  let used = Date.now(), hidden = false, started = false;

  // ---------- small parts ----------
  /** An element. A prop with a dash ('aria-label', 'data-x') is an attribute; empty children are left out. */
  function el(tag, props, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
      if (!key.includes('-')) node[key] = value;
      else if (value !== null && value !== undefined) node.setAttribute(key, value);
    }
    node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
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
  /** One line of icon + words; tone: '' | 'ac-soft' | 'ac-ok' | 'ac-warn' | 'ac-bad'. */
  const line = (name, words, tone) => el('p', {className: ('ac-line ' + (tone || '')).trim()}, icon(name), el('span', {textContent: words}));
  const button = (words, onclick, className) =>
    el('button', {type: 'button', textContent: words, onclick, className: ('ac-button ' + (className || '')).trim()});

  /** One of the agreed states in place of what `box` holds. `again` is a function: a button; when busy it is called
      by itself, without a button. `icon`: another picture, for a search that found nothing (a tick says all is well). */
  function state(box, kind, {words, again, icon: other} = {}) {
    const [name, tone] = other ? [other, ''] : KINDS[kind];
    const card = el('div', {className: 'ac-card ac-state'}, line(name, words || SAY[kind] || '', tone),
      again && !['reading', 'busy'].includes(kind) ? button(kind === 'empty' ? 'Read it again' : 'Try again', again) : null);
    box.replaceChildren(card);
    if (kind === 'busy' && again) setTimeout(() => { if (card.isConnected) again(); }, AGAIN_MS);
  }
  /** The state for an error of call(). */
  function problem(box, error, again) {
    const closed = CLOSED.includes(error.code);
    const kind = closed || error.code === 'refused' ? 'refused' : ['offline', 'busy'].includes(error.code) ? error.code : 'failed';
    state(box, kind, {words: error.message, again: closed ? null : again});
    if (error.code === 'sign_in_again') {
      box.firstChild.append(el('a', {className: 'ac-button ac-main', href: SIGN_IN, target: '_top', textContent: 'Sign in'}));
    }
  }

  /** The server's 2026-12-22[ 14:05:10.123] as 22-Dec-26[ 14:05], our pages' date format. */
  function date(text) {
    const m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}:\d{2}))?/.exec(String(text || ''));
    return m ? `${m[3]}-${MONTHS[Number(m[2]) - 1]}-${m[1].slice(2)}${m[4] ? ' ' + m[4] : ''}` : String(text || '');
  }
  /** 150000 -> 1,50,000. What is not a number could not be read; it is never shown as 0. */
  const number = (n) => (typeof n === 'number' && Number.isFinite(n) ? n.toLocaleString('en-IN', {maximumFractionDigits: 20}) : SAY.failed);

  // ---------- the server ----------
  /** GET one whitelisted method. Rejects with an Error {message, code}: the server's own sentence and code when it gave
      them, else code 'offline', 'timeout', 'busy', 'refused' or 'failed'. */
  async function call(method, args) {
    const sent = Object.entries(args || {}).filter(([, value]) => value !== null && value !== undefined);
    const fail = (message, code) => Object.assign(new Error(message), {code});
    let answer, data = null;
    try {
      answer = await fetch('/api/method/' + method + (sent.length ? '?' + new URLSearchParams(sent) : ''), {
        credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(ANSWER_MS),
        headers: {Accept: 'application/json', 'X-Frappe-CSRF-Token': document.querySelector('meta[name=csrf-token]').content}});
      data = await answer.json();
    } catch (error) {
      if (!answer) throw error.name === 'TimeoutError' ? fail(SAY.noAnswer, 'timeout') : fail(SAY.offline, 'offline');
      if (error.name === 'TimeoutError') throw fail(SAY.noAnswer, 'timeout');
      // else: not our server's answer; judged by its status below
    }
    if (answer.ok && data && data.message !== undefined) return data.message;
    let words = '';
    try { words = JSON.parse(JSON.parse(data._server_messages)[0]).message || ''; } catch (e) { /* it gave no sentence */ }
    if ([502, 503, 504].includes(answer.status)) throw fail(words || SAY.busy, 'busy');
    if (answer.status === 403) throw fail(words || SAY.refused, (data && data.code) || 'refused');
    throw fail(words || SAY.noAnswer, (data && data.code) || 'failed');
  }

  // ---------- the way between the views ----------
  const main = () => document.getElementById('ac-main');
  const note = () => document.getElementById('ac-note');
  const go = (hash) => { location.hash = hash; };

  /** ['settings', 'app', 'key'] of '#/settings/app/key'; null when it cannot be read. */
  function route() {
    try { return location.hash.replace(/^#?\/?/, '').split('/').filter(Boolean).map(decodeURIComponent); } catch (e) { return null; }
  }
  function leave() {
    if (now && typeof now.leave === 'function') now.leave();
    now = null;
  }
  function show() {
    const way = route();
    const known = way && (!way.length || views.has(way[0]));
    const [name, ...parts] = known && way.length ? way : ['home'];
    const view = views.get(name);
    hidden = false;
    note().replaceChildren(...(known ? [] : [line('warning', SAY.unknown, 'ac-warn')]));
    if (!view) return;
    if (now && now.name === name && view.change) {
      view.change(now.box, parts);
      return;
    }
    leave();
    const title = document.getElementById('ac-title');
    title.textContent = view.title;
    document.title = view.title === 'Admin' ? 'Admin' : view.title + ' - Admin';
    for (const link of document.querySelectorAll('#ac-nav a')) {
      if (link.dataset.view === name) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
    const box = el('div', {className: 'ac-view ac-view-' + name});
    main().replaceChildren(box);
    now = {name, box, leave: null};
    now.leave = view.open(box, parts);
    if (started) { // not on the first screen: the page has just been opened there
      title.focus({preventScroll: true});
      window.scrollTo(0, 0);
    }
    started = true;
  }
  function register(name, view) {
    views.set(name, view);
  }

  // ---------- keys ----------
  function keys(event) {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || hidden || !now) return;
    const at = document.activeElement;
    const typing = at && at.matches('input,textarea,select');
    const search = at && at.matches('input[type=search]');
    if (event.key === '/' && !typing) {
      const field = [...now.box.querySelectorAll('input[type=search]')].find((each) => each.offsetParent);
      if (field) { event.preventDefault(); field.focus(); field.select(); }
    } else if ((event.key === 'ArrowDown' || event.key === 'ArrowUp') && (!typing || search)) {
      // Within the pane that has the focus: the list and the detail are two ways of their own.
      const pane = (at && at.closest('.ac-list,.ac-detail')) || now.box;
      const rows = [...pane.querySelectorAll('a.ac-row,button.ac-row')].filter((row) => row.offsetParent);
      const next = rows[rows.indexOf(at) + (event.key === 'ArrowDown' ? 1 : -1)];
      if (next && !(search && event.key === 'ArrowUp')) { event.preventDefault(); next.focus(); }
    } else if (event.key === 'Escape') {
      if (typing) { if (!at.value || !search) at.blur(); return; } // a filled search field is emptied by the browser first
      const way = route() || [];
      if (way.length < 2) return;
      const from = location.hash;
      go('#/' + way[0]);
      setTimeout(() => {
        const row = now && [...now.box.querySelectorAll('a.ac-row')].find((each) => each.offsetParent && each.getAttribute('href') === from);
        if (row) row.focus();
      }, 0);
    }
  }

  // ---------- hidden when nobody uses the page ----------
  function hide() {
    leave();
    hidden = true;
    main().replaceChildren(el('div', {className: 'ac-card ac-state'}, line('lock', SAY.hidden),
      button('Show again', () => { used = Date.now(); show(); }, 'ac-main')));
  }
  function tick() {
    if (!hidden && now && Date.now() - used >= HIDE_MS) hide();
  }
  // The page may have slept with the computer: look first, then count this as use.
  const use = () => { tick(); used = Date.now(); };

  // ---------- light, dark, outdoor ----------
  function looks() {
    const choose = document.getElementById('ac-look'), root = document.documentElement;
    const set = () => { if (choose.value) root.setAttribute('data-look', choose.value); else root.removeAttribute('data-look'); };
    // Inside the Desk session.js passes the Desk's look on. Alone, start with the look chosen on the Desk (only read here).
    if (window.top === window) {
      try {
        const kept = JSON.parse(localStorage.getItem('cloud-desk-look') || '{}').theme;
        if (['light', 'dark'].includes(kept)) choose.value = kept;
      } catch (e) { /* none kept: follow the computer */ }
    }
    choose.onchange = set;
    set();
  }

  function start() {
    if (!main()) return; // the refusal page
    looks();
    const nav = document.getElementById('ac-nav');
    const closed = (nav.getAttribute('data-closed') || '').split(' '); // this person is refused there; the calls check it
    nav.replaceChildren(...[...views].filter(([name, view]) => view.nav !== false && !closed.includes(name)).map(([name, view]) =>
      el('a', {href: '#/' + (name === 'home' ? '' : name), 'data-view': name, textContent: view.nav || view.title})));
    for (const kind of ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart']) addEventListener(kind, use, {passive: true, capture: true});
    document.addEventListener('visibilitychange', tick);
    document.addEventListener('keydown', keys);
    addEventListener('hashchange', show);
    // Back from /admin-computer the browser may bring an old copy of the page: read everything again.
    addEventListener('pageshow', (event) => { if (event.persisted) location.reload(); });
    show();
    setInterval(tick, 1000);
  }
  document.addEventListener('DOMContentLoaded', start); // after every deferred script has registered its view

  const look = () => document.documentElement.getAttribute('data-look') || ''; // the look chosen in the header
  window.AdminConsole = {register, go, call, look, el, icon, line, button, state, problem, date, number};
}());
