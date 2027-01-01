// Ctrl + the key above Tab is the Desk's, but a Desk that hangs hears nothing. When the person pressed it and the Desk's page has given no answer for 6 seconds, a
// small box of ours asks: wait, or load the Desk again. It goes by itself when the page answers; nothing loads again by itself (owner, 1 January 2027).
// The key goes to the Desk with an id and the Desk's own page answers with it (CONTRACT.md 9): a page that hangs cannot. Written with AI assistance (Claude).
'use strict';

const TEXT = { message: "The Desk isn't answering.", detail: "What isn't saved will be lost.", buttons: ['Wait', 'Load again'] };

class Silent {
  static AFTER = 6000;     // ms without an answer. A big sheet keeps the Desk busy for some seconds: that is not worth a question
  static LATE = 1500;      // ms the clock may come late. Later: the PC slept or this program stood still, and the page had no time either
  #mine = null; #last = 0;
  // there(): the Desk is in front; may(): a person can see a box of ours now;
  // box(text, signal) -> Promise of whether to load again; load(); log(text); now()
  constructor(app) { this.app = app; }
  get waits() { return !!this.#mine; }
  get shown() { return !!this.#mine && this.#mine.shown; }

  // The id for a key that goes to a Desk that answers. Only the key without Shift starts the time, and once more while one waits is nothing new.
  pressed(word) {
    const id = 'k' + ++this.#last;
    if (word === 'app-next' && !this.#mine) this.#wait(this.#mine = { id, shown: false, stop: new AbortController(), timer: null });
    return id;
  }
  taken(id) {
    if (!this.#mine || this.#mine.id !== id) return;
    if (this.#mine.shown) this.app.log('page: answers again');
    this.clear();
  }
  #wait(mine) {
    clearTimeout(mine.timer);
    const due = this.app.now() + Silent.AFTER;
    mine.timer = setTimeout(() => { if (this.app.now() - due > Silent.LATE) this.#wait(mine); else this.#show(mine); }, Silent.AFTER);
  }
  async #show(mine) {
    if (!this.app.may()) { this.clear(); return; }
    mine.shown = true;
    this.app.log('page: slow to answer, the person is asked');
    const again = await this.app.box(TEXT, mine.stop.signal).catch(() => false);
    if (this.#mine !== mine) return;      // it answered in the same moment, or the page went
    this.#mine = null;
    if (again) this.app.load();
  }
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

module.exports = { Silent, TEXT };
