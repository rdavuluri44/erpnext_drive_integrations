// Our page for a Desk tab whose own load failed without a connection (P198, 29 December 2026; offline.js). It shows
// what the background holds and changes when the copy does; the background takes the tab back to the Desk.
// Written with AI assistance (Claude).
'use strict';
(() => {
  const style = document.createElement('style');
  style.textContent = tcOfflineView.CSS + 'html,body{height:100%}';
  document.head.append(style);
  const root = document.getElementById('lists');
  const show = (state) => tcOfflineView.fill(root, state && state.items);
  show(null);
  // Asked again every 3 s: the answer keeps the lines current, and the ask wakes a worker that ended, which then finds
  // this tab and takes it back once the Desk answers (nothing else would wake it).
  const hello = () => chrome.runtime.sendMessage({type: 'offline-page-hello'}, (state) => {
    void chrome.runtime.lastError;
    if (state) show(state);
  });
  hello();
  setInterval(hello, 3000);
  chrome.runtime.onMessage.addListener((msg) => { if (msg && msg.type === 'offline-page') show(msg); });
})();
