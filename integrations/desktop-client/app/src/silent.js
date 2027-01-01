// Ctrl + the key above Tab is the Desk's, but a Desk that hangs hears nothing. When the person pressed it and the Desk's page has given no answer for 6 seconds, a
// small box of ours asks: wait, or load the Desk again. It goes by itself when the page answers; nothing loads again by itself (owner, 1 January 2027).
// The key goes to the Desk with an id and the Desk's own page answers with it (CONTRACT.md 9): a page that hangs cannot. Written with AI assistance (Claude).
'use strict';

class Silent {
  static AFTER = 6000;     // ms without an answer. A big sheet keeps the Desk busy for some seconds: that is not worth a question
  static LATE = 1500;      // ms the clock may come late. Later: the PC slept or this program stood still, and the page had no time either
  static QUIET = 1000;     // ms the open box takes no key, and no click on "Load again": it can come up while the person types or clicks
  #mine = null; #last = 0;
  // there(): the Desk is in front; held(): another box holds our window, and so the page; may(): a person can see a box of ours now;
  // box(signal) -> Promise of whether to load again; load(); log(text); now()
  constructor(app) { this.app = app; }
  get waits() { return !!this.#mine; }
  get shown() { return !!this.#mine && this.#mine.shown; }

  // The id for a key that goes to a Desk that answers. Only the key without Shift starts the time, and once more while one waits is nothing new.
  pressed(word) {
    const n = ++this.#last;
    if (word === 'app-next' && !this.#mine) this.#wait(this.#mine = { n, shown: false, stop: new AbortController(), timer: null });
    return 'k' + n;
  }
  // The answer to that key, or to any after it: the page runs. A late one to a key before says nothing about now.
  taken(id) {
    const n = /^k[1-9][0-9]{0,15}$/.test(id) ? Number(id.slice(1)) : 0;
    if (!this.#mine || n < this.#mine.n || n > this.#last) return;
    if (this.#mine.shown) this.app.log('page: answers again');
    this.clear();
  }
  #wait(mine) {
    clearTimeout(mine.timer);
    const due = this.app.now() + Silent.AFTER;
    mine.timer = setTimeout(() => { if (this.app.now() - due > Silent.LATE) this.#wait(mine); else this.#show(mine); }, Silent.AFTER);
  }
  async #show(mine) {
    if (this.app.held()) return;      // freed() begins anew
    if (!this.app.may()) { this.clear(); return; }
    mine.shown = true;
    this.app.log('page: slow to answer, the person is asked');
    const again = await this.app.box(mine.stop.signal).catch(() => false);
    if (this.#mine !== mine) return;      // it answered in the same moment, or the page went
    this.#mine = null;
    if (again) this.app.load();
  }
  // What the box's page says: true loads again, null came too early to be meant. "Wait" counts at once.
  static chose(act, open) { return act !== 'load_again' ? false : open >= Silent.QUIET ? true : null; }
  // Whether the open box takes this key, `open` ms after it came up. Never one that is held down, nor one with Ctrl, Alt or Win.
  static takes(input, open) { return input.type !== 'keyDown' || (open >= Silent.QUIET && !input.isAutoRepeat && !input.control && !input.alt && !input.meta); }
  // Another box of Windows has closed. It had stopped the page: the time begins anew.
  freed() { if (this.#mine && !this.#mine.shown) this.#wait(this.#mine); }
  // Something of ours came in front of the Desk.
  look() { if (this.#mine && !this.app.there()) this.clear(); }
  clear() {
    const mine = this.#mine;
    if (!mine) return;
    this.#mine = null;
    clearTimeout(mine.timer);
    mine.stop.abort();
  }
}

module.exports = { Silent };
