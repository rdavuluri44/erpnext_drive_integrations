// The Web app's tab strip (P257; owner, 15 December 2026). Drawn from the extension's state in session storage
// (background.js keeps it): one tab per open site, the one in front marked; "Sites" shows the tiles. A click asks the
// extension; the extension's state comes back here. Everything from the settings is put in as text, never as HTML.
//
// The window's title tells tcwindow (thinclient-web-ctl, as root, reading sway's window titles) what to show:
//   "tcweb-tabs ACTIVE HEIGHT OPEN"
// ACTIVE: the site in front, or "-" (the tiles); HEIGHT: the row's height in screen pixels (site windows go under it);
// OPEN: "SITE:SEQ", the last request to open a site (thinclient-web-ctl opens its window once per SEQ), or "-".
// P276: then DESK: "SEQ:PATH" (PATH in base64url), the last address of the Desk a page here tried to open
// (thinclient-web-ctl opens it in the Desk, once per SEQ), or "-".
// 27 December 2026 (owner: "yes, build the + tab and ask admin button"): then ADDR: "SEQ:+N:URL" (URL in base64url), the
// last allowed address typed in the + tab +N (thinclient-web-ctl opens it as that tab's window, once per SEQ), or "-".
// The + at the end of the row opens such a tab; while it has no window of its own, this page draws its address box, or
// our page for a refused address (blocked.js), below the row. ACTIVE may be "+N".
// 28 December 2026: then UP: how many times Ctrl was let go in a Web window after Ctrl+` (keys.js), or "-":
// thinclient-web-ctl tells the Desk once per new number. Then WORD: "SEQ:commands" (Alt+Space) or "SEQ:home"
// (Alt+Home), the last of those keys pressed in a Web window while the Desk takes them (keys.js), or "-":
// thinclient-web-ctl tells the Desk the word once per new SEQ. Then TYPED: "SEQ:TEXT" (TEXT in base64url), the letters
// typed in a Web window after Alt+Space before the Desk's box had the keyboard (keys.js; 0 to 100 characters, "SEQ:"
// when none, at most TYPED_B64_MAX in base64url, about 140 for 100 plain letters), or "-": thinclient-web-ctl hands
// them to the Desk's command box once per new SEQ, also when empty; the background clears it after a few seconds.
// tcwindow believes this title only from this window (found by its app id, which a site cannot take).
// Written with AI assistance (Claude).
(() => {
  const row = document.getElementById('row');
  const strip = document.getElementById('tabs');
  const home = document.getElementById('home');
  const tiles = document.getElementById('tiles');
  const page = document.getElementById('page');
  const pageBox = document.getElementById('page-box');
  let pageKey = '';
  let cfg = {sites: []};
  let st = {tabs: [], active: '', open: null};

  const send = (msg) => chrome.runtime.sendMessage(msg, () => void chrome.runtime.lastError);
  const siteOf = (id) => (cfg.sites || []).find((s) => s.id === id);

  function icon(site, cls) {
    const box = document.createElement('span');
    box.className = cls;
    if (site && site.icon && /^data:image\//.test(site.icon)) {
      const img = document.createElement('img');
      img.src = site.icon;
      img.alt = '';
      box.append(img);
    } else {
      box.textContent = ((site && site.name) || '?').trim().charAt(0).toUpperCase();
    }
    return box;
  }

  const TITLE_LONG_MAX = 3000;
  const TYPED_B64_MAX = 400;    // 100 characters of 3 bytes each in UTF-8 (tcwindow's STRIP_TITLE allows no more)
  function title() {
    const h = Math.max(1, Math.ceil(row.getBoundingClientRect().height * (window.devicePixelRatio || 1)));
    const open = st.open && siteOf(st.open.site) ? `${st.open.site}:${st.open.seq}` : '-';
    const desk = st.desk && st.desk.path ? `${st.desk.seq}:${b64url(st.desk.path)}` : '-';
    const sw = Number.isInteger(st.sw) && st.sw > 0 ? String(st.sw) : '-';   // Ctrl+` asked for the Desk (20 Dec 2026)
    const addr = st.addr && st.addr.url && /^\+[0-9]{1,6}$/.test(st.addr.tab || '')
      ? `${st.addr.seq}:${st.addr.tab}:${b64url(st.addr.url)}` : '-';               // a typed address (27 Dec 2026)
    // the two long words together stay well under 4 KB (review, 27 December 2026): a typed address waits while a long
    // Desk address is asked for (both are cleared after a few seconds)
    const both = desk.length + addr.length > TITLE_LONG_MAX;
    const up = Number.isInteger(st.up) && st.up > 0 ? String(st.up) : '-';   // Ctrl let go after Ctrl+` (28 Dec 2026)
    const word = st.word && Number.isInteger(st.word.seq) &&
      (st.word.word === 'commands' || st.word.word === 'home' || st.word.word === 'app-previous')
      ? `${st.word.seq}:${st.word.word}` : '-';                               // Alt+Space, Alt+Home (28 Dec 2026)
    const letters = st.typed && Number.isInteger(st.typed.seq) && typeof st.typed.text === 'string'
      ? b64url(st.typed.text) : null;
    const typed = letters !== null && letters.length <= TYPED_B64_MAX ? `${st.typed.seq}:${letters}` : '-';  // Alt+Space
    const text = `tcweb-tabs ${st.active || '-'} ${h} ${open} ${desk} ${sw} ${both ? '-' : addr} ${up} ${word} ${typed}`;
    if (document.title !== text) document.title = text;
  }

  function b64url(text) {
    const bytes = new TextEncoder().encode(text);
    let bin = '';
    for (const b of bytes) bin += String.fromCharCode(b);
    return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  function plusIcon() {
    const box = document.createElement('span');
    box.className = 'icon plus';
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 20 20');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', 'M10 2a8 8 0 1 0 0 16a8 8 0 1 0 0-16M2 10h16M10 2c3 3 3 13 0 16M10 2c-3 3-3 13 0 16');
    svg.append(path);
    box.append(svg);
    return box;
  }

  // Back, Forward and Reload on the left of a site's tab and a + tab (owner, 28 December 2026: "in each tab, left: back,
  // forward, reload (half circle), built like the x"; then "build all of it"): arrows and a circle with an arrow, greyed
  // out when there is nowhere to go; while the page loads, the Reload picture turns (once a second; not when the person
  // asked for less motion) and a click stops the page (its name stays "Reload"). Drawn exactly as the Windows client's
  // tabs (pages/web.js, web.css): one path each in 0 0 20 20, 16 by 16 pixels in a 24 by 24 button.
  // Built like the x: part of the tab, not a button of their own for the keyboard (the page's own Alt+Left, Alt+Right
  // and F5 work in it). The worker keeps what is behind and ahead (background.js, st.hist, st.load); the window is the
  // one the person sees in the tab: the site's second window while it is open. On narrow tabs only the tab in front
  // shows them (tabs.css); the x stays on the right.
  const NAV_NAMES = {back: 'Back', forward: 'Forward', reload: 'Reload'};
  const NAV_ICONS = {
    back: 'M12 4 6 10l6 6',
    forward: 'm8 4 6 6-6 6',
    reload: 'M4 10a6 6 0 0 1 10.6-3.9L16 8M16 3.5V8h-4.5',
  };

  function navState(t) {
    const id = st.second && st.second.site === t.site ? st.second.tab : t.tab;
    if (id === null || id === undefined || t.win === null) return {back: false, forward: false, reload: false, loading: false};
    const h = (st.hist || {})[id];
    const loading = !!(st.load || {})[id];
    if (!h || !Array.isArray(h.list) || !h.list.length) return {back: false, forward: false, reload: true, loading};
    const here = h.list[h.at] || '';
    const page = (st.pages || {})[id];
    const ours = here.startsWith(chrome.runtime.getURL('blocked.html'));   // our page: its own Back, to the website before
    return {back: ours ? typeof page === 'string' && /^https:/.test(page) : h.at > 0,
            forward: h.at < h.list.length - 1, reload: true, loading};
  }

  function navButtons(t) {
    const s = navState(t);
    const box = document.createElement('span');
    box.className = 'nav';
    for (const name of ['back', 'forward', 'reload']) {
      const on = s[name];
      const act = name === 'reload' && on && s.loading ? 'stop' : name;
      const b = document.createElement('span');
      b.className = 'navb' + (on ? '' : ' off') + (act === 'stop' ? ' busy' : '');
      b.setAttribute('role', 'button');
      b.setAttribute('aria-label', NAV_NAMES[name]);
      b.title = NAV_NAMES[name];
      if (!on) b.setAttribute('aria-disabled', 'true');
      b.dataset.nav = act;
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 20 20');
      svg.setAttribute('aria-hidden', 'true');
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', NAV_ICONS[name]);
      svg.append(path);
      b.append(svg);
      box.append(b);
    }
    return box;
  }

  // A + tab (27 December 2026): its page's host as its name; "New tab" while it has none (owner, 27 December 2026).
  function plusTab(t) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'tab has-nav';
    b.setAttribute('role', 'tab');
    b.setAttribute('aria-selected', String(st.active === t.site));
    b.dataset.site = t.site;
    b.title = t.host || 'New tab';
    const name = document.createElement('span');
    name.className = 'name';
    name.textContent = t.host || 'New tab';
    const x = document.createElement('span');
    x.className = 'close';
    x.textContent = '×';
    x.dataset.close = t.site;
    b.append(navButtons(t), plusIcon(), name, x);
    return b;
  }

  // Below the row: the tiles, or a + tab's box or our page while it has no window of its own.
  function renderPage() {
    const t = (st.tabs || []).find((x) => x.site === st.active && x.plus && x.win === null);
    const key = t ? `${t.site} ${t.view} ${t.url}` : '';
    page.hidden = !t || !t.view;
    tiles.hidden = !!t;
    if (key === pageKey) return;
    pageKey = key;
    if (!t || !t.view) { pageBox.replaceChildren(); return; }
    if (t.view === 'box') {
      tcBlocked.drawBox(pageBox, t.text, (text, reply) => chrome.runtime.sendMessage({cmd: 'go', site: t.site, text},
        (a) => { void chrome.runtime.lastError; reply(a); }));
    } else {
      tcBlocked.draw(pageBox, {url: t.url, from: '', never: cfg.never || []},
        {send: (msg, cb) => chrome.runtime.sendMessage(msg, (a) => { void chrome.runtime.lastError; cb && cb(a); }),
         cancel: () => send({cmd: 'box', site: t.site}),
         open: () => send({cmd: 'open-allowed', site: t.site})});   // allowed meanwhile: the tab opens it
    }
  }

  function render() {
    strip.replaceChildren();
    for (const t of st.tabs || []) {
      if (t.plus) { strip.append(plusTab(t)); continue; }
      const site = siteOf(t.site);
      if (!site) continue;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'tab has-nav' + (t.win === null ? ' waiting' : '');
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', String(st.active === t.site));
      b.dataset.site = t.site;
      b.title = site.name;
      const name = document.createElement('span');
      name.className = 'name';
      name.textContent = site.name;
      const x = document.createElement('span');
      x.className = 'close';
      x.textContent = '×';
      x.title = 'Close ' + site.name;
      x.dataset.close = t.site;
      b.append(navButtons(t), icon(site, 'icon'), name, x);
      strip.append(b);
    }
    const plus = document.createElement('button');   // the + at the end of the row (27 December 2026)
    plus.type = 'button';
    plus.className = 'tab new';
    plus.dataset.new = '1';
    plus.setAttribute('aria-label', 'New tab');
    plus.textContent = '+';
    strip.append(plus);
    home.setAttribute('aria-selected', String(!st.active));
    renderPage();
    title();
  }

  // The tiles, without a heading above them (owner, 28 December 2026: "remove 'Web' above the tiles"; the app is called
  // "Browser" where a person reads its name).
  function renderTiles() {
    tiles.replaceChildren();
    const grid = document.createElement('div');
    grid.className = 'grid';
    tiles.append(grid);
    if (!(cfg.sites || []).length) {
      const p = document.createElement('p');
      p.className = 'empty';
      p.textContent = 'No sites are set up for this thin client.';
      grid.append(p);
      return;
    }
    for (const site of cfg.sites) {
      const a = document.createElement('a');
      a.className = 'tile';
      a.href = '#';
      a.dataset.open = site.id;
      const name = document.createElement('div');
      name.className = 'tname';
      name.textContent = site.name;
      a.append(icon(site, 'big'), name);
      grid.append(a);
    }
  }

  strip.addEventListener('click', (e) => {
    if (e.target.closest('[data-new]')) { send({cmd: 'new'}); return; }
    const nav = e.target.closest('[data-nav]');     // Back, Forward, Reload (28 December 2026); greyed out: the tab
    if (nav && nav.getAttribute('aria-disabled') !== 'true') {
      e.stopPropagation();
      const tab = nav.closest('[data-site]');
      if (tab) send({cmd: 'nav', site: tab.dataset.site, act: nav.dataset.nav});
      return;
    }
    const x = e.target.closest('[data-close]');
    if (x) { e.stopPropagation(); send({cmd: 'close', site: x.dataset.close}); return; }
    const b = e.target.closest('[data-site]');
    if (b) send({cmd: 'activate', site: b.dataset.site});
  });
  // A middle click closes a tab, as in a browser.
  strip.addEventListener('auxclick', (e) => {
    const b = e.target.closest('[data-site]');
    if (b && e.button === 1) send({cmd: 'close', site: b.dataset.site});
  });
  home.addEventListener('click', () => send({cmd: 'activate', site: ''}));
  tiles.addEventListener('click', (e) => {
    const a = e.target.closest('[data-open]');
    if (!a) return;
    e.preventDefault();
    send({cmd: 'open', site: a.dataset.open});
  });

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === 'session' && changes.st && changes.st.newValue) { st = changes.st.newValue; render(); }
  });
  window.addEventListener('resize', title);

  // P374: the sites can change while the Web window is open; every 30 seconds the tiles and the strip are drawn again
  // from sites.json when it changed (nothing is reloaded: the open sites and the strip's state stay).
  let cfgText = '';
  setInterval(() => {
    fetch(chrome.runtime.getURL('sites.json'), {cache: 'no-store'}).then((r) => r.text()).then((text) => {
      if (!text || text === cfgText) return;
      cfgText = text;
      cfg = Object.assign({sites: []}, JSON.parse(text) || {});
      renderTiles();
      render();
    }).catch(() => {});
  }, 30000);

  fetch(chrome.runtime.getURL('sites.json'), {cache: 'no-store'}).then((r) => r.text()).catch(() => '{}').then((text) => {
    cfgText = text;
    let d = {};
    try { d = JSON.parse(text) || {}; } catch (e) { /* none yet */ }
    cfg = Object.assign(cfg, d);
    renderTiles();
    chrome.storage.session.get(['st'], (got) => {
      if (got && got.st) st = got.st;
      render();
      // The Desk asked for a site as the Web app started (thinclient-web-ctl: "#open=SITE"): it opens as a tab.
      const want = (location.hash.match(/^#open=([a-z][a-z0-9-]{0,31})$/) || [])[1];
      if (want) {
        history.replaceState(null, '', location.pathname);
        send({cmd: 'open', site: want});
      }
    });
  });
})();
