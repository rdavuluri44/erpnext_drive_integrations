// The Windows client's own pages (P198). The app gives the facts (window.wcPage, CONTRACT.md section 4); the agreed
// texts stand in each page's HTML. Everything the app gives is shown as text only. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage;
  const all = (what) => document.querySelectorAll(what);
  const text = (v, most) => (typeof v === 'string' ? v : '').replace(/[\u0000-\u001f\u007f\u200e\u200f\u202a-\u202e\u2066-\u2069]+/g, ' ')
    .trim().slice(0, most);

  // Only a real click or key of the person counts, and one press acts once until the app says something new.
  // Allow waits: the question can come up under a mouse that is already clicking. For its first second in sight, and again
  // when it changes, neither mouse nor key can allow; Decline always works. The app checks the same.
  // So does "Load again", which loses what is not saved.
  const allow = document.querySelector('[data-act=allow],[data-act=load_again]'), WAIT = 1000;
  let seen = Infinity, shows = 0, down = 0;
  addEventListener('pointerdown', () => { down = performance.now(); }, true);
  const early = (since) => !(since >= seen + WAIT);
  function appeared() {
    const mine = ++shows;
    seen = Infinity;
    requestAnimationFrame(() => setTimeout(() => {
      if (mine !== shows) return;
      seen = performance.now();
      setTimeout(buttons, WAIT + 20);
    }));
  }
  function buttons() { for (const b of all('button')) b.disabled = working || pressed || (b === allow && early(performance.now())); }

  let pressed = false;
  function act(name) {
    if (pressed || !wc) return;
    pressed = true;
    buttons();
    wc.act(name);
    // The app normally changes the page; when nothing comes, the person can press again.
    setTimeout(free, 3000);
  }
  let working = false;
  function free() { pressed = false; buttons(); }
  for (const b of all('button[data-act]')) b.addEventListener('click', (e) => {
    // A mouse button that went down too early counts for nothing, however late it comes up.
    if (e.isTrusted && !(b === allow && early(e.detail ? down : performance.now()))) act(b.dataset.act);
  });
  const escape = document.body.dataset.escape;
  if (escape) addEventListener('keydown', (e) => { if (e.isTrusted && e.key === 'Escape') act(escape); });

  function row(item) {
    const title = typeof item === 'string' ? item : item && item.title;
    if (!text(title, 300)) return null;
    const li = document.createElement('li');
    li.textContent = text(title, 300);
    const detail = typeof item === 'object' ? text(item.detail, 300) : '';
    if (detail) { const s = document.createElement('small'); s.textContent = detail; li.append(s); }
    return li;
  }

  function show(state) {
    if (!state || typeof state !== 'object') state = {};
    const names = Array.isArray(state.items) ? state.items.map((a) => text(a, 60)).filter(Boolean).join(', ') : '';
    const until = text(state.until, 5);
    const values = {code: until ? 'pause' : text(state.code, 80), app: names, name: text(state.name, 80), product: text(state.product, 60), until, left: text(state.left, 8)};
    for (const e of all('[data-value]')) e.textContent = values[e.dataset.value];
    // data-when: the state's codes this part belongs to; "-" is every other code
    const codes = [...all('[data-when]')].flatMap((e) => e.dataset.when.split(' '));
    const code = codes.includes(values.code) ? values.code : '-';
    for (const e of all('[data-when]')) e.hidden = !e.dataset.when.split(' ').includes(code);
    const items = state.items && typeof state.items === 'object' ? state.items : {};
    let any = false;
    for (const part of all('[data-list]')) {
      const given = items[part.dataset.list];
      const rows = (Array.isArray(given) ? given.slice(0, 200) : []).map(row).filter(Boolean);
      part.querySelector('ul').replaceChildren(...rows);
      part.hidden = !rows.length;
      any = any || rows.length > 0;
    }
    for (const e of all('[data-no-lists]')) e.hidden = any;
    working = values.code === 'working';
    document.body.setAttribute('aria-busy', String(working));
    if (allow) appeared();
    free();
    const focus = [...all('[data-focus]')].find((e) => e.offsetParent !== null);
    if (focus && (!document.activeElement || document.activeElement === document.body)) focus.focus();
  }

  const read = () => Promise.resolve(wc && wc.state()).then(show, () => {});
  if (wc) wc.on('state', read);
  read();
})();
