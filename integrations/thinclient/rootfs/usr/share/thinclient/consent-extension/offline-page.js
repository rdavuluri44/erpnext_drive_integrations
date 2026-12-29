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
  chrome.runtime.sendMessage({type: 'offline-page-hello'}, (state) => { void chrome.runtime.lastError; show(state); });
  chrome.runtime.onMessage.addListener((msg) => { if (msg && msg.type === 'offline-page') show(msg); });
})();
