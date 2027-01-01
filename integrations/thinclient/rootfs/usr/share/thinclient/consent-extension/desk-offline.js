// The last copy without a connection, in the Desk's own page (P198, 29 December 2026; offline.js has the rules). Runs at
// document start in the top frame of every page; it acts only in the Desk's own page (the background says which origin
// that is, as for desk-look.js), never in a window another page opened.
//
// - Hands the Desk's lines to the background: the Desk posts {source: 'desk', type: 'keep-offline', inbox, tasks} on its
//   own window after each reading of the Inbox (only when tc-info's "can" has "offline-1229"); with it goes the page's
//   signed-in user (#ph-tc-data, as for the lock's name). At each load the user alone goes too, so a copy of another
//   person, or of nobody (Guest), is cleared.
// - Tells the background when this browser says the network went ("offline") or came back ("online"): it tests the
//   Desk's address at once.
// - Draws the cover when the background says so: the agreed texts and the lines (offline-view.js), full screen, in a
//   modal dialog of a closed shadow root, so nothing of the Desk can be clicked or typed into meanwhile and no page
//   script can reach it. A page script that removes it, or Esc, brings it back while the connection is away. The Desk
//   stays loaded underneath and is as it was when the connection comes back. Never on the Desk's sign-in page. While it
//   is up the page asks the background every few seconds and takes it off at "off" or when no answer comes (a worker
//   that ended and started again), so it can never stay for good.
// - Tests the Desk's address from this page when the background asks ("offline-probe"): the same request, from the
//   page's own address, so a Desk on a private or loopback address is not mistaken for gone by Local Network Access.
// Written with AI assistance (Claude).
(() => {
  if (window.top !== window || window.opener) return;
  let desk = false;
  let pending = null;      // a copy the Desk sent before the background answered
  let on = false, items = null;
  let host = null, dialog = null, lists = null, asking = 0;
  const ASK_MS = 3000, PROBE_MS = 4000, PROBE_PATH = '/api/method/ping';
  const atLogin = () => location.pathname === '/login' || location.pathname.startsWith('/login/');

  function user() {
    let data = null;
    try { data = JSON.parse((document.getElementById('ph-tc-data') || {}).textContent || 'null'); } catch (e) { data = null; }
    const u = data && typeof data.user === 'string' ? data.user.trim() : '';
    return u.length <= 254 ? u : '';
  }
  const send = (msg) => chrome.runtime.sendMessage(msg, () => void chrome.runtime.lastError);
  function keep(d) { send({type: 'offline-keep', inbox: d.inbox, tasks: d.tasks, user: user()}); }

  window.addEventListener('message', (e) => {
    const d = e.data;
    if (e.source !== window || e.origin !== location.origin || !d || typeof d !== 'object' || d.source !== 'desk' ||
        d.type !== 'keep-offline') return;
    if (desk) keep(d); else pending = d;
  });
  window.addEventListener('offline', () => { if (desk) send({type: 'offline-hint'}); });
  window.addEventListener('online', () => { if (desk) send({type: 'offline-hint'}); });

  function build() {
    host = document.createElement('thinclient-offline');
    const shadow = host.attachShadow({mode: 'closed'});
    const style = document.createElement('style');
    style.textContent = tcOfflineView.CSS + 'dialog{position:fixed;inset:0;width:100vw;height:100vh;max-width:none;' +
      'max-height:none;margin:0;padding:0;border:0;background:#f3f4f6;overflow:auto}dialog::backdrop{background:#f3f4f6}';
    const d = dialog = document.createElement('dialog');
    d.setAttribute('aria-label', 'No connection');
    lists = document.createElement('main');
    lists.className = 'tc-offline';
    d.append(lists);
    d.addEventListener('cancel', (e) => e.preventDefault());
    d.addEventListener('close', () => { if (on && d === dialog && d.isConnected) d.showModal(); });
    shadow.append(style, d);
  }
  function draw() {
    if (on && atLogin()) on = false;
    if (!on) {
      if (asking) { clearInterval(asking); asking = 0; }
      if (host) {
        if (dialog && dialog.open) dialog.close();   // first, so the place of typing comes back to the page
        host.remove();
        host = dialog = lists = null;
      }
      return;
    }
    if (!asking) asking = setInterval(ask, ASK_MS);
    if (!host) build();
    tcOfflineView.fill(lists, items);
    if (!host.isConnected) document.documentElement.append(host);
    if (!dialog.open) dialog.showModal();
  }
  // A page script cannot take the cover away: removed, it is put back. A dialog of the Desk's that opens meanwhile (a
  // key the Web window handed over) would come above it: the cover goes on top again.
  new MutationObserver((changes) => {
    if (!on || !host) return;
    if (!host.isConnected) { draw(); return; }
    if (changes.some((c) => c.type === 'attributes' && c.target !== host && c.target.open === true) && dialog.open) dialog.close();
  }).observe(document.documentElement || document, {childList: true, subtree: true, attributes: true, attributeFilter: ['open']});
  // A popover the Desk opens meanwhile comes above a modal dialog too: the cover goes on top again.
  window.addEventListener('toggle', (e) => {
    if (on && dialog && dialog.open && e.newState === 'open' && e.target !== dialog && e.target !== host) dialog.close();
  }, true);
  // The background still says "on"? Without an answer the cover goes.
  function ask() {
    let answered = false;
    const late = setTimeout(() => answer(null), 5000);   // no answer in 5 s: the cover goes
    const answer = (state) => {
      if (answered) return;
      answered = true;
      clearTimeout(late);
      if (!on) return;
      if (!state || state.on !== true) { on = false; } else { items = state.items; }
      draw();
    };
    try {
      chrome.runtime.sendMessage({type: 'offline-hello'}, (state) => { void chrome.runtime.lastError; answer(state); });
    } catch (e) {
      answer(null);   // the extension was reloaded: this page's script can no longer reach it
    }
  }
  async function probe() {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), PROBE_MS);
    try {
      await fetch(location.origin + PROBE_PATH, {method: 'HEAD', cache: 'no-store', credentials: 'omit', signal: stop.signal});
      return true;
    } catch (e) {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  // While the cover is up no key reaches the Desk underneath (its own keys would open its menus and dialogs).
  for (const kind of ['keydown', 'keyup', 'keypress']) {
    window.addEventListener(kind, (e) => { if (on) { e.stopImmediatePropagation(); e.preventDefault(); } }, true);
  }

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (!desk || !msg || msg.origin !== location.origin || sender.id !== chrome.runtime.id) return;
    if (msg.type === 'offline-probe') { probe().then((up) => reply({up})); return true; }
    if (msg.type !== 'offline-cover' || typeof msg.on !== 'boolean') return;
    on = msg.on;
    items = msg.items;
    draw();
  });

  chrome.runtime.sendMessage({type: 'is-desk'}, (reply) => {
    void chrome.runtime.lastError;
    if (!reply || reply.desk !== true || reply.origin !== location.origin) return;
    desk = true;
    if (pending) { keep(pending); pending = null; }
    // Only a page that carries the Desk's data says who is signed in (another page of the Desk's address says nothing).
    const said = () => { if (document.getElementById('ph-tc-data')) send({type: 'offline-user', user: user()}); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', said, {once: true}); else said();
    chrome.runtime.sendMessage({type: 'offline-hello'}, (state) => {
      void chrome.runtime.lastError;
      if (!state || typeof state.on !== 'boolean') return;
      on = state.on;
      items = state.items;
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', draw, {once: true}); else draw();
    });
  });
})();
