// In every frame of an outside website, before any script of the page: no file of this PC gets in by hand (dropped or pasted).
// Printing is stopped by SANDBOX in src/web.js, the file chooser in src/files.js.
'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const files = (d) => !!d && ([...d.types].includes('Files') || d.files.length > 0);
for (const name of ['dragenter', 'dragover', 'drop', 'paste', 'beforeinput'])
  addEventListener(name, (e) => {
    if (!files(e.dataTransfer || e.clipboardData)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (name === 'drop' || name === 'paste') ipcRenderer.send('wc-upload-stopped');
  }, true);
// The engine's own two are off together with printing (SANDBOX in src/web.js).
contextBridge.executeInMainWorld({ args: [(kind, text) => ipcRenderer.sendSync('wc-dialog', kind, text)], func: (ask) => {
  window.alert = (text = '') => { ask('alert', String(text)); };
  window.confirm = (text = '') => ask('confirm', String(text)) === true;
} });
