// The person's colour and mode on our own pages of the Web window (P198; owner, 27 December 2026: six colour themes,
// chosen by each person; 28 December 2026: "i need the same look in both places. so get it here on tc"). The background
// keeps {colour, dark} in session storage as `look` (from the Desk, through thinclient-web-ctl); this script only puts the
// name in <html data-colour> and the mode in <html data-theme>. colours.css holds the values: a name that is not in its
// list gives the default, and nothing of the name ever reaches a style. Before the Desk has said anything: the default.
// Written with AI assistance (Claude).
(() => {
  const root = document.documentElement;
  function put(look) {
    const name = look && typeof look.colour === 'string' && /^[a-z]{1,20}$/.test(look.colour) ? look.colour : '';
    if (name) root.setAttribute('data-colour', name); else root.removeAttribute('data-colour');
    root.setAttribute('data-theme', look && look.dark === true ? 'dark' : 'light');
  }
  put(null);
  chrome.storage.session.get(['look'], (got) => { void chrome.runtime.lastError; put(got && got.look); });
  chrome.storage.onChanged.addListener((changes, area) => { if (area === 'session' && changes.look) put(changes.look.newValue); });
  // Back in front (the person may have changed the colour in the Desk meanwhile): read it now.
  const ask = () => chrome.runtime.sendMessage({cmd: 'look'}, () => void chrome.runtime.lastError);
  window.addEventListener('focus', ask);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') ask(); });
})();
