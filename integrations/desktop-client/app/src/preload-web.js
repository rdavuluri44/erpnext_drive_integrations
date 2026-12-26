// In every frame of an outside website, before any script of the page: no file of this PC gets in by hand (dropped or pasted), and
// nothing is printed: Windows' print dialog could make a file. The file chooser is stopped in src/files.js.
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
contextBridge.executeInMainWorld({ func: () => {
  Object.defineProperty(window, 'print', { value: () => {}, writable: false, configurable: false });
  const { apply } = Reflect, command = Document.prototype.execCommand;
  Object.defineProperty(Document.prototype, 'execCommand', { value: function execCommand(name, ...more) { name = String(name); return name.toLowerCase() === 'print' ? false : apply(command, this, [name, ...more]); }, writable: false, configurable: false });
  delete HTMLVideoElement.prototype.requestPictureInPicture;
  Object.defineProperty(Document.prototype, 'pictureInPictureEnabled', { value: false, enumerable: true });
} });
