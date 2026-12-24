// The sign-in page reloads itself once when a part of it fails to load (owner, 21 December 2026, next-build list).
// Seen on a laptop's second start of v1.13: the sign-in page stopped at "Failed to fetch dynamically imported module:
// .../flow/stages/identification/chunks/<name>.js" while the network was still coming up; the same file loaded a moment
// later. Runs in the page's own world (the manifest's "world": "MAIN") from document_start, in the top frame only, on
// the sign-in service's flow pages (path /if/flow/...) and nowhere else.
//
// Once: a mark in the tab's session storage (kept across a reload, per tab and site). A page opened afresh (a link, a
// redirect, the Desk sending the person to sign in) clears it, so every new sign-in has its one silent reload; the
// reload this script makes keeps it. When a part fails again after that reload, the page shows the agreed text with a
// "Try again" button (owner, 22 December 2026, Table 8 of the next thin-client update: "agree all eight screens"):
// the button loads the page again, the mark kept, so a page that keeps failing shows the text again (no loop).
(() => {
  if (!/^\/if\/flow\//.test(location.pathname)) return;
  const MARK = 'thinclient-signin-reloaded';
  // The agreed texts (owner, 22 December 2026, Table 8).
  const TEXT_NOT_LOADED = 'The sign-in page did not load. Check the network, then press Try again.';
  const TEXT_TRY_AGAIN = 'Try again';
  let navigation = '';
  try { navigation = (performance.getEntriesByType('navigation')[0] || {}).type || ''; } catch (e) { /* older */ }
  try { if (navigation !== 'reload') sessionStorage.removeItem(MARK); } catch (e) { return; }
  // Chromium's text for a module that could not be fetched, with Firefox's and Safari's for completeness.
  const FAILED = /Failed to fetch dynamically imported module|error loading dynamically imported module|Importing a module script failed/;
  let shown = false;
  // The text over the whole page (the page itself is broken), its own styles inline so the page's cannot change it.
  const show = () => {
    if (shown) return;
    shown = true;
    const place = () => {
      const box = document.createElement('div');
      box.id = 'thinclient-signin-failed';
      box.setAttribute('role', 'alert');
      box.style.cssText = 'position:fixed;inset:0;z-index:2147483647;display:flex;flex-direction:column;'
        + 'align-items:center;justify-content:center;gap:24px;background:#ffffff;color:#1f1f1f;'
        + 'font:18px/1.4 "DejaVu Sans",sans-serif;text-align:center;padding:24px';
      const line = document.createElement('p');
      line.style.cssText = 'margin:0;max-width:40em';
      line.textContent = TEXT_NOT_LOADED;
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = TEXT_TRY_AGAIN;
      button.style.cssText = 'font:inherit;padding:10px 28px;border:0;border-radius:6px;background:#1a73e8;'
        + 'color:#ffffff;cursor:pointer';
      button.addEventListener('click', () => location.reload());
      box.appendChild(line);
      box.appendChild(button);
      (document.body || document.documentElement).appendChild(box);
      try { button.focus(); } catch (e) { /* not focusable yet */ }
    };
    if (document.body || document.readyState !== 'loading') place();
    else document.addEventListener('DOMContentLoaded', place, {once: true});
  };
  const failed = () => {
    try {
      if (sessionStorage.getItem(MARK)) { show(); return; }
      sessionStorage.setItem(MARK, String(Date.now()));
    } catch (e) { return; }
    location.reload();
  };
  const text = (value) => String((value && (value.message || value.reason)) || value || '');
  window.addEventListener('unhandledrejection', (e) => { if (FAILED.test(text(e.reason))) failed(); });
  window.addEventListener('error', (e) => {
    const t = e.target;
    if (t && t !== window && (t.tagName === 'SCRIPT' || (t.tagName === 'LINK' && /stylesheet|modulepreload/.test(t.rel)))) {
      if (new URL(t.src || t.href, location.href).origin === location.origin) failed();   // the page's own part
    } else if (FAILED.test(text(e.message) + ' ' + text(e.error))) {
      failed();
    }
  }, true);
})();
