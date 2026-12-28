// The person's colour and mode, from the Desk's own page (P198; owner, 27 December 2026: six colour themes; 28 December
// 2026: "i need the same look in both places. so get it here on tc"). Runs after colours.js in the top frame of every
// page; it acts only in the Desk's own page (the background says which origin that is, as for desk-link.js).
//
// What counts, only the name and light or dark, never a value:
//   the Desk's message on its own window {source: 'desk', type: 'look', colour, dark} (the same as the Windows client's
//       desktopClient.look(name, dark)), each time the person changes the colour or the mode;
//   until the first such message: the page's own <html data-colour> (the colour kept with the person, in the page from
//       the server) and <html data-theme> (light, dark, or auto: then this browser's light or dark), but only when that
//       name is in the list. A page of the Desk's address that carries no such name (a print view, a page of the business
//       system in a window of its own) says nothing, so it never puts the Desk's colour back to the default (review of
//       28 December 2026); the sign-out resets it in thinclient-web-ctl.
// A name that is not in the list, in the Desk's own message, gives the default (colours.js). When the page comes to the
// front again, the look is sent again, but only once the Desk's own message has come (the page's attribute may be old).
// A window of its own (<html class="ph-own">) or any window another page opened never speaks: the Desk sends it no
// look message, so its colour is the one it loaded with (recheck of 28 December 2026).
// With the look goes the page's signed-in user (the Desk's #ph-tc-data, as for the lock's name), so the thin client can
// drop a look that is not the open Work session's person's; it is compared there and kept nowhere. The look goes to our drawings in this page (tcLook) and
// to the background, which hands it to the thin client for the Web window (thinclient-consent-host, thinclient-web-ctl).
// Nothing is sent from any other page, so before the sign-in and after the sign-out the default counts; the thin client
// forgets the look at the sign-out and at every kiosk start. Written with AI assistance (Claude).
(() => {
  if (window.top !== window || window.opener) return;
  let said = null;      // the Desk's last look message: {colour, dark}
  let sent = '';
  let desk = false;

  const dark = () => {
    if (said) return said.dark;
    const theme = document.documentElement.getAttribute('data-theme');
    if (theme === 'dark') return true;
    if (theme === 'light') return false;
    return typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: dark)').matches;
  };
  const colour = () => (said ? said.colour : document.documentElement.getAttribute('data-colour'));
  const own = () => !!(document.documentElement.classList && document.documentElement.classList.contains('ph-own'));
  function user() {
    let data = null;
    try { data = JSON.parse((document.getElementById('ph-tc-data') || {}).textContent || 'null'); } catch (e) { data = null; }
    const u = data && typeof data.user === 'string' ? data.user.trim() : '';
    return u.length <= 254 ? u : '';
  }

  function tell() {
    if (!desk || own() || (!said && !tcLook.has(colour()))) return;
    tcLook.set(colour(), dark());
    const now = tcLook.get();
    const who = user();
    const key = now.colour + (now.dark ? ' dark' : ' light');
    if (key === sent || !who) return;
    sent = key;
    chrome.runtime.sendMessage({type: 'tc-look', colour: now.colour, dark: now.dark, user: who}, () => void chrome.runtime.lastError);
  }

  window.addEventListener('message', (e) => {
    const d = e.data;
    if (e.source !== window || e.origin !== location.origin || !d || typeof d !== 'object' || d.source !== 'desk' ||
        d.type !== 'look' || typeof d.colour !== 'string' || d.colour.length > 20 || typeof d.dark !== 'boolean') return;
    said = {colour: d.colour, dark: d.dark};
    tell();
  });

  chrome.runtime.sendMessage({type: 'is-desk'}, (reply) => {
    void chrome.runtime.lastError;
    if (!reply || reply.desk !== true || reply.origin !== location.origin) return;
    desk = true;
    tell();
    if (typeof MutationObserver === 'function') {
      new MutationObserver(tell).observe(document.documentElement, {attributes: true, attributeFilter: ['data-colour', 'data-theme']});
    }
    if (typeof matchMedia === 'function') {
      const scheme = matchMedia('(prefers-color-scheme: dark)');
      if (scheme && typeof scheme.addEventListener === 'function') scheme.addEventListener('change', tell);
    }
    if (typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', () => { if (said && document.visibilityState === 'visible') { sent = ''; tell(); } });
    }
  });
})();
