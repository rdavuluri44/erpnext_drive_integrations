// Boxes of Windows over our window: a page's own message (alert, confirm), our question about unsaved work, a file or print window. While one is open our
// window takes no click and no key, so whoever brings the window to the front must get the box. Written with AI assistance (Claude).
'use strict';
const { BaseWindow, dialog, powerMonitor } = require('electron');

class Boxes {
  static LOOK = 200;      // ms between two looks whether the box before has gone
  static JUST = 20;       // seconds since the last key or click at this PC, for a box that a person has closed
  static NO_MORE = 'Prevent this app from creating additional dialogs';      // the engine's own words
  #line = Promise.resolve(); #passing = false;
  // window(), log(text)
  constructor(app) { this.app = app; this.shown = false; }
  get open() { const w = this.app.window(); return !!w && !w.isDestroyed() && !w.isEnabled(); }

  // The messages of a page of ours and of the pages embedded in it; name(frame): 'Desk', 'local page' or 'embedded page', all that the log says. In the
  // engine's place (lib/browser/api/web-contents.ts, the same box and buttons), because it gives a second box no owner: that one could lie behind our window.
  // Here it waits until the one before has gone. many: from the second box of an address on it has the engine's tick against more of them (`safeDialogs`).
  watch(wc, name, many = false) {
    const open = new Set(), asked = new Map();      // asked: how many boxes of each address, -1: no more
    wc.removeAllListeners('-run-dialog');
    wc.on('-run-dialog', (info, answer) => {
      const from = many ? (info.frame.origin === 'file://' ? info.frame.url : info.frame.origin) : '', over = () => asked.get(from) < 0;
      if (info.dialogType === 'prompt' || over()) return void answer(false, '');      // as the engine
      asked.set(from, (asked.get(from) || 0) + 1);
      const stop = new AbortController(), who = name(info.frame), tick = many && asked.get(from) > 1;
      open.add(stop);
      this.#line = this.#line.then(async () => {
        const { yes, noMore } = await this.#show(info, who, stop.signal, tick, over);
        if (stop.signal.aborted || wc.isDestroyed()) return;
        if (noMore) asked.set(from, -1);
        answer(yes, '');
      }).catch(() => {}).finally(() => open.delete(stop));
    });
    const end = () => { for (const s of open) s.abort(); open.clear(); };
    wc.on('-cancel-dialogs', end);      // the page has gone
    wc.once('destroyed', end);
  }
  async #show(info, who, signal, tick, over) {
    while (this.open && !signal.aborted) await new Promise(done => setTimeout(done, Boxes.LOOK));
    const w = this.app.window();
    if (signal.aborted || !w || w.isDestroyed() || over()) return { yes: false };
    this.app.log('box: open, ' + who);
    this.shown = true;
    const asks = info.dialogType === 'confirm';
    try {
      const { response, checkboxChecked } = await dialog.showMessageBox(w, { message: info.messageText, signal, checkboxLabel: tick ? Boxes.NO_MORE : '', ...(asks ? { buttons: ['OK', 'Cancel'], defaultId: 0, cancelId: 1 } : { buttons: ['OK'], defaultId: -1, cancelId: 0 }) });
      return { yes: response === 0, noMore: !!checkboxChecked };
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

  // The last box has closed: Windows says it (WM_ENABLE), mostly while that box still has the front. Seen twice: Windows then gave the front to another program
  // that lay behind. So our window asks for it, now and once more when the box has gone. Only a program that has the front, or had the last key or click, gets it
  // from Windows: a person who works in another program keeps that one. That holds for 200 seconds after a key or click, so a box that ends by itself later asks for nothing.
  closed() {
    const w = this.app.window(), asks = () => {
      if (!w || w.isDestroyed() || !w.isEnabled() || !w.isVisible() || w.isMinimized() || powerMonitor.getSystemIdleTime() > Boxes.JUST) return;
      w.focus();
      w.flashFrame(false);      // with a no Windows lets our button in the taskbar flash
    };
    asks();
    setImmediate(asks);
  }
}

module.exports = { Boxes };
