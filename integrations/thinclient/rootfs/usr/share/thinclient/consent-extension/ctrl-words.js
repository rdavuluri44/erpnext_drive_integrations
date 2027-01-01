// The Desk's keys in every frame of the kiosk browser (P198, the owner's points of 28 December 2026, "build all of it,
// with picture B"; the Windows client's CONTRACT lines 1 and 2 of that day). Runs at document start in every frame of
// every page (the Desk's own page, its applications' frames, other sites' frames, windows the Desk opened).
// - Ctrl+` and Ctrl+Tab (Shift too; Ctrl+` by the key's place, KeyboardEvent.code "Backquote") are left to the page as
//   before (the Desk page and our own applications' pages read them); this script only tells the background that one
//   was pressed, so the Ctrl release that follows reaches the Desk whatever page has the keyboard then.
// - Ctrl let go after one of them ("Control" up, or any key up without Ctrl): the background tells the Desk "ctrl-up",
//   once for that press. A Ctrl+` in the Web window arms it too (the background hears it from thinclient-web-ctl): the
//   Desk then gets the keyboard with Ctrl still held.
// - From that press until Ctrl is let go, the arrow keys, Enter and Esc with Ctrl held are taken here (no page sees
//   them) and the Desk gets the words "left", "right", "up", "down", "enter" and "cancel" (Esc) instead; only while the
//   Desk said it takes them ("keys-1228" in its hello's can; the background knows it). A Desk page from before that
//   gets the keys as before.
// - Ctrl+Tab and Ctrl+Shift+Tab in the Desk's own tab (its page and every frame in it), while the Desk's hello names
//   "tab-keys-1228" (P369 steps 3-5, the Desk's tabs in Chat, Mail and the ERP; agreed with the Desk side for this
//   build, 28 December 2026): taken here before any page sees them, so a page's own relay never sends them a second
//   time, and the Desk gets the word "tab-next" / "tab-previous" once for each press (a key's repeats while it is held
//   are swallowed, not told: one press, one step). Then the release and the words as after any other press. Without
//   "tab-keys-1228", or in any other tab (a window the Desk opened), they stay the page's as before. The Browser window
//   and the Personal profile are browsers of their own without this extension: their Ctrl+Tab is their own tabs'.
// - A Desk that does not answer (1 January 2027; tcfrozen.py): while the Desk's page answers "key-taken", sway takes
//   Ctrl+` in the Desk's window before any page sees it; in the Desk's own tab ("taken", from the background) this
//   script then tells when Ctrl goes down and when it is let go, so the Desk's "ctrl-up" still comes once, after that
//   press, also when Ctrl was let go before the press had come round.
// Only real key presses count (isTrusted). The background tells every frame when a press elsewhere armed it, and when
// it is over, and whether this frame's tab is the Desk's that takes the tab keys. Written with AI assistance (Claude).
(() => {
  const WORDS = {ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down', Enter: 'enter', Escape: 'cancel'};
  let armed = false;      // a press of Ctrl+` or Ctrl+Tab is waiting for Ctrl to be let go
  let words = false;      // the Desk takes the words
  let tabKeys = false;    // this frame is in the Desk's own tab and the Desk takes Ctrl+Tab ("tab-keys-1228")
  let taken = false;      // 1 January 2027: this frame is in the Desk's own tab and the Desk answers "key-taken"
  const tell = (msg) => { try { chrome.runtime.sendMessage(Object.assign({type: 'ctrl-words'}, msg), () => void chrome.runtime.lastError); } catch (e) { /* reloaded */ } };

  window.addEventListener('keydown', (e) => {
    if (!e.isTrusted) return;
    if (taken && e.key === 'Control' && !e.repeat) tell({what: 'ctrl', down: true});
    if (tabKeys && e.ctrlKey && !e.altKey && !e.metaKey && e.key === 'Tab') {
      e.preventDefault();
      e.stopImmediatePropagation();
      armed = true;
      if (!e.repeat) tell({what: 'tab', back: e.shiftKey === true});
      return;
    }
    if (e.ctrlKey && !e.altKey && !e.metaKey && (e.code === 'Backquote' || e.key === 'Tab')) {
      armed = true;
      if (!e.repeat) tell({what: 'press'});
      return;
    }
    if (armed && words && e.ctrlKey && WORDS[e.key]) {
      e.preventDefault();
      e.stopImmediatePropagation();
      tell({what: 'word', word: WORDS[e.key]});
    }
  }, true);

  window.addEventListener('keyup', (e) => {
    if (!e.isTrusted) return;
    if (taken && e.key === 'Control') {
      armed = false;
      tell({what: 'ctrl', down: false});   // the background sends ctrl-up once, after the press
      return;
    }
    if (!armed) return;
    if (e.key === 'Control' || !e.ctrlKey) {
      armed = false;
      tell({what: 'up'});
    }
  }, true);

  chrome.runtime.onMessage.addListener((msg, sender) => {
    if (!msg || msg.type !== 'ctrl-words-armed' || sender.id !== chrome.runtime.id) return false;
    armed = msg.on === true;
    words = msg.words === true;
    tabKeys = msg.tabs === true;
    taken = msg.taken === true;
    return false;
  });
  chrome.runtime.sendMessage({type: 'ctrl-words', what: 'hello'}, (a) => {
    void chrome.runtime.lastError;
    if (a && typeof a === 'object') {
      words = a.words === true; tabKeys = a.tabs === true; taken = a.taken === true; armed = armed || a.on === true;
    }
  });
})();
