// In every frame of the Desk's view and of outside websites, before any script of the page: a file that a page makes itself (blob:,
// data:) is read here, before the engine would write it to the disk. What the server sends is taken in src/files.js. And print, find
// and zoom, which this engine has no keys for: after the page, when it left them alone.
'use strict';
const { contextBridge, ipcRenderer } = require('electron');
contextBridge.executeInMainWorld({
  args: [(name, bytes) => ipcRenderer.send('wc-file', name, bytes), () => ipcRenderer.send('wc-file', '', null), () => ipcRenderer.send('wc-file-link')],
  func: (give, lost, link) => {
    const { apply } = Reflect, A = HTMLAnchorElement, make = URL.createObjectURL, drop = URL.revokeObjectURL, click = A.prototype.click, send = EventTarget.prototype.dispatchEvent;
    const get = window.fetch, read = Blob.prototype.arrayBuffer, later = setTimeout, made = new Map();
    URL.createObjectURL = function createObjectURL(what) {
      const address = apply(make, URL, [what]);
      if (what instanceof Blob) made.set(address, what);
      return address;
    };
    // Pages take the address back right after the click.
    URL.revokeObjectURL = function revokeObjectURL(address) { address = String(address); later(() => { made.delete(address); apply(drop, URL, [address]); }, 15000); };
    const take = (a) => {
      if (!a.hasAttribute('download')) return false;
      if (!/^(?:blob|data):/i.test(a.href)) { link(); return false; }
      const blob = made.get(a.href), name = a.download || (blob && blob.name) || '';
      (blob ? apply(read, blob, []) : apply(get, window, [a.href]).then((r) => apply(Response.prototype.arrayBuffer, r, []))).then((bytes) => give(name, bytes), lost);
      return true;
    };
    A.prototype.click = function click_() { if (!take(this)) apply(click, this, []); };
    // A link that is in no page: its click never comes past the window.
    EventTarget.prototype.dispatchEvent = function dispatchEvent(e) {
      return this instanceof A && e && e.type === 'click' && !this.isConnected && take(this) ? true : apply(send, this, [e]);
    };
    addEventListener('click', (e) => {
      if (e.defaultPrevented) return;
      const a = e.composedPath().find((n) => n instanceof A);
      if (a && take(a)) e.preventDefault();
    });
  },
});
// The engine reports no click in a frame of another site to src/app.js. A page can never open anything by it, only have the Desk ask.
for (const name of ['pointerdown', 'keydown']) addEventListener(name, (e) => { if (e.isTrusted) ipcRenderer.send('wc-click'); }, true);
addEventListener('keydown', (e) => {
  if (!e.isTrusted || !e.ctrlKey || e.altKey || !/^[pf0+=_-]$/i.test(e.key)) return;
  const { key, code, shiftKey: shift } = e;
  setTimeout(() => { if (!e.defaultPrevented) ipcRenderer.send('wc-key', { key, code, control: true, alt: false, shift }); });
});
