// Keys in every window of the Web app (its sites' pages, in every frame, and the tab strip's own page, tabs.html).
// The keys of 25 December 2026 (P198, the agreed list of 25 December 2026, section 1; the same keys as the Windows
// client), replacing the shared keys of 24 December 2026 and the tab keys of 20 December 2026:
// - Ctrl+Tab moves to the next tab of the strip, Ctrl+Shift+Tab to the previous one (the tiles first, then the sites in
//   their order, round). Replaces Ctrl+PageDown / Ctrl+PageUp (owner, 20 December 2026: "keep Ctrl+Pg.up/down on image
//   to change between tabs of one app"), which are no longer taken here: they are left to the pages (the editor's
//   previous / next sheet). Alt+PageUp / Alt+PageDown: no job from us either.
// - Ctrl+` switches apps (by the key's place, the one above Tab: KeyboardEvent.code "Backquote", whatever the keyboard
//   layout types there). Replaces Ctrl+Tab of 24 December 2026 (Alt+Tab of 20 December 2026 before it). The Web window
//   is the app in front, and the Desk page owns the rotation: here the key asks for "to-desk", which the strip's title
//   carries to thinclient-web-ctl (its sixth word). It hides the Web window, the Desk gets the keyboard with Ctrl still
//   held, and the Desk page (which sees /web/status "switched" go up) goes on with its rotation there. A held key
//   (repeat) asks once. Ctrl+Shift+` and Alt+Tab are not taken.
// Chromium gives keys to the page first in an app window (--app), and every Web window is one; the key is taken here,
// before the site's own script sees it. Only a real key press counts (isTrusted). F5 and Ctrl+R are never taken: a
// site can be reloaded.
// Written with AI assistance (Claude).
(() => {
  const ask = (msg) => { try { chrome.runtime.sendMessage(msg, () => void chrome.runtime.lastError); } catch (e) { /* reloaded */ } };
  window.addEventListener('keydown', (e) => {
    if (!e.isTrusted || !e.ctrlKey || e.altKey || e.metaKey) return;
    if (!e.shiftKey && e.code === 'Backquote') {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (!e.repeat) ask({cmd: 'to-desk'});
      return;
    }
    if (e.key !== 'Tab') return;
    e.preventDefault();
    e.stopImmediatePropagation();
    ask({cmd: 'step', by: e.shiftKey ? -1 : 1});
  }, true);
})();
