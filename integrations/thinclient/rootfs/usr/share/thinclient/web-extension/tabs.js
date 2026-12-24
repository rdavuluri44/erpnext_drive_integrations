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
// tcwindow believes this title only from this window (found by its app id, which a site cannot take).
// Written with AI assistance (Claude).
(() => {
  const row = document.getElementById('row');
  const strip = document.getElementById('tabs');
  const home = document.getElementById('home');
  const tiles = document.getElementById('tiles');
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

  function title() {
    const h = Math.max(1, Math.ceil(row.getBoundingClientRect().height * (window.devicePixelRatio || 1)));
    const open = st.open && siteOf(st.open.site) ? `${st.open.site}:${st.open.seq}` : '-';
    const desk = st.desk && st.desk.path ? `${st.desk.seq}:${b64url(st.desk.path)}` : '-';
    const sw = Number.isInteger(st.sw) && st.sw > 0 ? String(st.sw) : '-';   // Ctrl+Tab asked for the Desk (20 Dec 2026)
    const text = `tcweb-tabs ${st.active || '-'} ${h} ${open} ${desk} ${sw}`;
    if (document.title !== text) document.title = text;
  }

  function b64url(text) {
    const bytes = new TextEncoder().encode(text);
    let bin = '';
    for (const b of bytes) bin += String.fromCharCode(b);
    return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  function render() {
    strip.replaceChildren();
    for (const t of st.tabs || []) {
      const site = siteOf(t.site);
      if (!site) continue;
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'tab' + (t.win === null ? ' waiting' : '');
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
      b.append(icon(site, 'icon'), name, x);
      strip.append(b);
    }
    home.setAttribute('aria-selected', String(!st.active));
    title();
  }

  function renderTiles() {
    tiles.replaceChildren();
    const h1 = document.createElement('h1');
    h1.textContent = 'Web';
    const grid = document.createElement('div');
    grid.className = 'grid';
    tiles.append(h1, grid);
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
