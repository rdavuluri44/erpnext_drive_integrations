// In our own pages only (https://wc.invalid): window.wcPage (CONTRACT.md 4). src/main.js checks again who speaks and what is said.
'use strict';
const { contextBridge, ipcRenderer } = require('electron');
if (process.isMainFrame && self.origin === 'https://wc.invalid') {
  let state = null, waiting = [];
  const all = [];
  ipcRenderer.on('wc', (e, name, json) => {
    if (name !== 'state') return;
    state = JSON.parse(json);
    for (const done of waiting) done(state);
    waiting = [];
    for (const fn of all) try { fn(state); } catch { /* the page's own */ }
  });
  contextBridge.exposeInMainWorld('wcPage', {
    state: () => state || new Promise((done) => waiting.push(done)),
    on: (name, fn) => { if (name === 'state' && typeof fn === 'function') all.push(fn); },
    // Beside support's question goes which one was on the screen; beside a website's tab, which one.
    act: (name, id) => ipcRenderer.send('wc', 'act', JSON.stringify(id !== undefined ? [name, id] : state && state.id ? [name, state.id] : [name])),
  });
  ipcRenderer.send('wc', 'hello', '[]');
}
