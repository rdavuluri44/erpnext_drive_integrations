// Boxes of Windows over our window: a page's own message (alert, confirm), our question about unsaved work, a file or print window. While one is open our
// window takes no click and no key, so whoever brings the window to the front must get the box. Written with AI assistance (Claude).
'use strict';
const { BaseWindow, dialog } = require('electron');

class Boxes {
  static LOOK = 200;      // ms between two looks whether the box before has gone
  #line = Promise.resolve(); #passing = false;
  // window(), log(text)
  constructor(app) { this.app = app; this.shown = false; }
  get open() { const w = this.app.window(); return !!w && !w.isDestroyed() && !w.isEnabled(); }

  // The messages of a page of ours and of the pages embedded in it; name(frame): 'Desk', 'local page' or 'embedded page', all that the log says. In the
  // engine's place (lib/browser/api/web-contents.ts, the same box and buttons), because it gives a second box no owner: that one could lie behind our window.
  // Here it waits until the one before has gone.
  watch(wc, name) {
    const open = new Set();
    wc.removeAllListeners('-run-dialog');
    wc.on('-run-dialog', (info, answer) => {
      if (info.dialogType === 'prompt') return void answer(false, '');      // as the engine
      const stop = new AbortController(), who = name(info.frame);
      open.add(stop);
      this.#line = this.#line.then(async () => {
        const yes = await this.#show(info, who, stop.signal);
        if (!stop.signal.aborted && !wc.isDestroyed()) answer(yes, '');
      }).catch(() => {}).finally(() => open.delete(stop));
    });
    const end = () => { for (const s of open) s.abort(); open.clear(); };
    wc.on('-cancel-dialogs', end);      // the page has gone
    wc.once('destroyed', end);
  }
  async #show(info, who, signal) {
    while (this.open && !signal.aborted) await new Promise(done => setTimeout(done, Boxes.LOOK));
    const w = this.app.window();
    if (signal.aborted || !w || w.isDestroyed()) return false;
    this.app.log('box: open, ' + who);
    this.shown = true;
    const asks = info.dialogType === 'confirm';
    try {
      const { response } = await dialog.showMessageBox(w, { message: info.messageText, signal, ...(asks ? { buttons: ['OK', 'Cancel'], defaultId: 0, cancelId: 1 } : { buttons: ['OK'], defaultId: -1, cancelId: 0 }) });
      return response === 0;
    } finally { this.shown = false; }
  }

  // The open box to the front. Electron cannot name the box, but Windows gives the front to it when another window of ours that has the front goes away: that is
  // one of a point's size that nobody sees. A window that was put away gives it to the box as it comes back. Both are checked with the real window at every build.
  front() {
    const w = this.app.window();
    if (!this.open || this.#passing) return;
    this.#passing = true;
    setTimeout(() => { this.#passing = false; }, 100);      // our window gets the front for a moment on the way: that is not one more wish
    if (w.isMinimized()) { w.restore(); return; }
    try {
      const { x, y } = w.getBounds(), passing = new BaseWindow({ parent: w, x, y, width: 1, height: 1, frame: false, show: false, skipTaskbar: true, opacity: 0 });
      passing.show();
      passing.destroy();
    } catch { /* the window ended meanwhile */ }
  }
}

module.exports = { Boxes };
