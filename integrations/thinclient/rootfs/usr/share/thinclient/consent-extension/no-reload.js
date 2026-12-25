// P198, the keys of 25 December 2026 (owner: F5, Ctrl+R, Ctrl+F5 and Ctrl+Shift+R do nothing, in every frame of the
// Desk window): a reload would throw away what the person has open in the Desk. Runs in every frame of every page of
// the kiosk browser (the manifest: all frames, frames without an address of their own too, at document start) and
// cancels those keys in the capture phase, before the page or Chromium acts on them. Chromium's reload is not a
// reserved key, so a cancelled key press does not reload. F5 is cancelled with any modifier (Shift+F5 reloads too).
// The Web window's browser does not load this extension: there F5 and Ctrl+R keep reloading other sites. Every other
// key is left alone; Chromium's own print preview (Cancel, Esc) is not a page, so no script runs there.
// Written with AI assistance (Claude).
(() => {
  const isReload = (e) => e.key === 'F5' || e.code === 'F5' ||
    (e.ctrlKey && !e.altKey && !e.metaKey && (e.code === 'KeyR' || (typeof e.key === 'string' && e.key.toLowerCase() === 'r')));
  window.addEventListener('keydown', (e) => { if (isReload(e)) e.preventDefault(); }, true);
})();
