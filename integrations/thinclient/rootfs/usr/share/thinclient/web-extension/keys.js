// Keys in every window of the Web app (its sites' pages, in every frame, and the tab strip's own page, tabs.html).
// Ctrl+PageUp / Ctrl+PageDown move to the previous / next tab of the strip (owner, 20 December 2026: "keep
// Ctrl+Pg.up/down on image to change between tabs of one app"; replaces P276's Alt+PageUp / Alt+PageDown). Chromium
// gives keys to the page first in an app window (--app), and every Web window is one; the key is taken here, before
// the site's own script sees it. Only a real key press counts (isTrusted).
// Ctrl+Tab goes to the Desk (owner, 20 December 2026 with Alt+Tab; Ctrl+Tab from 24 December 2026, P198, the same
// keys as the Windows client; Alt+Tab and Ctrl+Shift+Tab are not taken): the Web window is the app in front, and the
// Desk page's own Ctrl+Tab switcher lists it as "Web"; here the key asks for "to-desk", which the strip's title carries
// to thinclient-web-ctl (its sixth word). It hides the Web window, the Desk gets the keyboard with Ctrl still held, and
// the Desk page (which sees /web/status "switched" go up) opens its switcher there. In an app window (--app) Chromium
// keeps no key for itself, so Ctrl+Tab reaches this page first.
// Written with AI assistance (Claude).
(() => {
  const ask = (msg) => { try { chrome.runtime.sendMessage(msg, () => void chrome.runtime.lastError); } catch (e) { /* reloaded */ } };
  window.addEventListener('keydown', (e) => {
    if (e.isTrusted && e.ctrlKey && !e.shiftKey && !e.altKey && !e.metaKey && e.key === 'Tab') {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (!e.repeat) ask({cmd: 'to-desk'});
      return;
    }
    if (!e.isTrusted || e.altKey || e.metaKey || e.shiftKey || !e.ctrlKey) return;
    if (e.key !== 'PageUp' && e.key !== 'PageDown') return;
    e.preventDefault();
    e.stopImmediatePropagation();
    ask({cmd: 'step', by: e.key === 'PageUp' ? -1 : 1});
  }, true);
})();
