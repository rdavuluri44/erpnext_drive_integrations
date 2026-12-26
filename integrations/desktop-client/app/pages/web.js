// The outside websites' row of tabs, one for each open site, and their tiles (as the thin client's Web app). Everything from the
// list is put in as text. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage, strip = document.getElementById('tabs'), home = document.getElementById('home'), grid = document.querySelector('.grid');
  if (!wc) return;
  const make = (kind, name, text) => { const e = document.createElement(kind); e.className = name; if (text !== undefined) e.textContent = text; return e; };
  const letter = (site, name) => { const e = make('span', name, (site.name || '?').trim().charAt(0).toUpperCase()); e.setAttribute('aria-hidden', 'true'); return e; };
  function show(state) {
    const { tabs = [], sites = [], active = '' } = state || {};
    strip.replaceChildren(...tabs.map((t) => {
      const b = make('div', 'tab');
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', String(t.id === active));
      b.tabIndex = 0;
      b.title = t.name;
      b.dataset.site = t.id;
      const x = make('button', 'close', '\u00d7');
      x.type = 'button';
      x.title = 'Close ' + t.name;
      x.setAttribute('aria-label', x.title);
      b.append(letter(t, 'icon'), make('span', 'name', t.name), x);
      return b;
    }));
    home.setAttribute('aria-selected', String(!active));
    grid.replaceChildren(...sites.map((s) => {
      const b = make('button', 'tile');
      b.type = 'button';
      b.dataset.open = s.id;
      b.append(letter(s, 'big'), make('span', 'tname', s.name));
      return b;
    }));
  }
  const site = (e) => { const b = e.target.closest('[data-site]'); return b && b.dataset.site; };
  strip.addEventListener('click', (e) => { const id = site(e); if (e.isTrusted && id) wc.act(e.target.closest('.close') ? 'close_site' : 'show_site', id); });
  strip.addEventListener('auxclick', (e) => { const id = site(e); if (e.isTrusted && id && e.button === 1) wc.act('close_site', id); });
  strip.addEventListener('keydown', (e) => { if (e.isTrusted && e.key === 'Enter' && e.target.matches('.tab')) wc.act('show_site', site(e)); });
  home.addEventListener('click', (e) => { if (e.isTrusted) wc.act('show_site', '-'); });
  grid.addEventListener('click', (e) => { const b = e.target.closest('[data-open]'); if (e.isTrusted && b) wc.act('open_site', b.dataset.open); });
  wc.on('state', show);
  Promise.resolve(wc.state()).then(show);
})();
