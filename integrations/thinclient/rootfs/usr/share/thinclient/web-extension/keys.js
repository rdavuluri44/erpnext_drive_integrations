// Keys in every window of the Web app (its sites' pages, in every frame, and our own pages: the tab strip, tabs.html,
// and our page for a refused address, blocked.html).
// The keys of 25 December 2026 (P198, the agreed list of 25 December 2026, section 1; the same keys as the Windows
// client), with the tabs popup and the Ctrl release of 28 December 2026 (P198, the owner's points of 28 December 2026,
// "build all of it, with picture B"; the Windows client's CONTRACT lines 1 and 2 of that day):
// - Ctrl+Tab / Ctrl+Shift+Tab open the tabs popup of the Web window: its tabs, most recently used first, in a box in the
//   lower half of the window (the Desk's apps popup is above the middle; never both open). Holding Ctrl, each press marks
//   the next (with Shift the one before), round the end; the arrow keys move the mark, Enter opens the marked tab, Esc
//   closes the popup without switching, letting go of Ctrl opens the marked tab, a click on a tab opens it and a click
//   beside the box closes it. A quick press and release opens the tab used before this one, without the popup showing
//   (as the Desk's quick Ctrl+`). Replaces the plain step to the next tab of the strip (25 December 2026). The popup and
//   its order are the background's (tabswitch.js); this script only reports the keys and draws the box when the
//   background says so, in the top frame of the window that has the keyboard, in a closed shadow root (the page's own
//   script cannot reach it). A tab is named as the strip names it: the site's name from the admin's list, or for a +
//   tab its page's host, "New tab" while it has none; never the website's own title.
//   Ctrl+PageUp / Ctrl+PageDown and Alt+PageUp / Alt+PageDown are not taken here: they are left to the pages.
// - Ctrl+` switches apps (by the key's place, the one above Tab: KeyboardEvent.code "Backquote", whatever the keyboard
//   layout types there). The Web window is the app in front, and the Desk page owns the rotation: here the key asks for
//   "to-desk", which the strip's title carries to thinclient-web-ctl (its sixth word). It hides the Web window, the Desk
//   gets the keyboard with Ctrl still held, and the Desk page goes on with its rotation there. A held key (repeat) asks
//   once. Alt+Tab is not taken. When Ctrl is let go here before the Web window is hidden (a quick press), the release
//   asks for "ctrl-up" (the title's eighth word), once, so the Desk still hears it (28 December 2026).
// - Ctrl+Shift+` (1 January 2027, tcfrozen.py; CONTRACT section 9: the key with and without Shift): only while the Desk
//   answers key-taken (the background says "taken", from desk.json, asked at every load and focus), it is kept from the
//   site and asked for as "desk-word" "app-previous" (the title's ninth word), once per press; thinclient-web-ctl hands
//   it to the Desk (the Web window hidden, as for Ctrl+`). Otherwise it stays the site's. Then the Ctrl release as
//   after Ctrl+`.
// - Alt+Space, Alt+` and Alt+Home (28 December 2026, the agreed list; the same words as the Windows client; Alt+` for
//   Home since the owner's "ya build it" of that day, Alt+Home still working): only when the
//   Desk's page takes the keys of 28 December (its hello named "keys-1228"; the background learns it from
//   thinclient-web-ctl through the native helper, desk.json): the key is kept from the site and asked for as
//   "desk-word" "commands" (the Desk's command box) or "home" (the Desk's home page), which the strip's title
//   carries to thinclient-web-ctl (its ninth word) and so to the Desk. A held key asks once. Without it they stay
//   the page's, as before. Only with Alt alone (no Ctrl, Shift or the Windows key), by the key's place
//   (KeyboardEvent.code). The letters typed after Alt+Space before the Desk's box has the keyboard go to that box
//   ("typed", the strip's tenth title word; see "Between the key and the box" below).
// Chromium gives keys to the page first in an app window (--app), and every Web window is one; the key is taken here,
// before the site's own script sees it. Only a real key press counts (isTrusted). F5 and Ctrl+R are never taken: a
// site can be reloaded.
// 28 December 2026 (owner: back, forward and reload in each tab of the strip): while a page loads, the strip's Reload
// button stops it; the worker asks this script in the page's top frame ({cmd: 'stop'}, from the extension's worker only,
// never from a page), which calls window.stop().
// Written with AI assistance (Claude).
(() => {
  const ask = (msg) => { try { chrome.runtime.sendMessage(msg, () => void chrome.runtime.lastError); } catch (e) { /* reloaded */ } };
  const MOVES = {ArrowLeft: 'left', ArrowUp: 'up', ArrowRight: 'right', ArrowDown: 'down', Enter: 'enter', Escape: 'cancel'};
  // 28 December 2026: Alt+Space, Alt+Home, for the Desk; Alt+` (the key above Tab, by its place) for Home too (owner,
  // 28 December 2026: "ya build it"; Alt+Home keeps working beside it)
  const ALT_WORDS = {Space: 'commands', Home: 'home', Backquote: 'home'};
  let deskWords = false;   // the Desk takes Alt+Space and Alt+Home (the background says; asked again at every focus)
  let deskTaken = false;   // 1 January 2027: the Desk answers key-taken (Ctrl+Shift+`)
  const learn = () => {
    try {
      chrome.runtime.sendMessage({cmd: 'desk-words'}, (r) => {
        void chrome.runtime.lastError;
        deskWords = !!r && r.on === true;
        deskTaken = !!r && r.taken === true;
      });
    } catch (e) { /* reloaded */ }
  };
  learn();
  window.addEventListener('focus', learn);
  let appHeld = false;    // Ctrl+` was pressed in this frame and Ctrl is not up yet
  let tabHeld = false;    // Ctrl+Tab was pressed in this frame and Ctrl is not up yet
  let pop = null;         // the tabs popup, while this frame draws it
  const stop = (e) => { e.preventDefault(); e.stopImmediatePropagation(); };
  // Between the key and the box (28 December 2026; as the Windows client, CONTRACT section 9): after Alt+Space,
  // Alt+`/Alt+Home or Ctrl+` the Desk's box takes the keyboard a moment later, so every key typed meanwhile is kept from
  // the page ("drive" typed quickly after Alt+Space never lands in a form of the website), until this page loses the
  // keyboard, HOLD_MS at most (4 seconds: the Desk waits 2.5 seconds for the answer to its ask, and the keyboard takes
  // about 1 second more to reach its box).
  // After Alt+Space only (not after Alt+`, Alt+Home or Ctrl+`), the letters typed meanwhile go to the Desk's command box:
  // single characters (Shift allowed; no Ctrl, Alt or the Windows key), in order, TYPED_MAX at most; Enter, Tab, Esc and
  // the other named keys are dropped. Exactly one {cmd: 'typed', text} for each Alt+Space, sent first when this page
  // loses the keyboard within the hold, also with no letters (text ''): the Desk makes Enter wait for it. A second
  // Alt+Space before that starts a new collection (the earlier one is dropped, never sent); Alt+`, Alt+Home or Ctrl+`
  // meanwhile drop it too. When the hold ends without the page losing the keyboard, nothing is sent. Never logged.
  const HOLD_MS = 4000;
  const TYPED_MAX = 100;
  let holdUntil = 0;
  let typed = null;       // the letters collected since Alt+Space (null: no Alt+Space to answer)
  const holding = () => holdUntil > 0 && Date.now() < holdUntil;
  const hold = (collect) => { holdUntil = Date.now() + HOLD_MS; typed = collect ? [] : null; };

  window.addEventListener('keypress', (e) => { if (e.isTrusted && holding()) stop(e); }, true);

  window.addEventListener('keydown', (e) => {
    if (!e.isTrusted) return;
    if (pop) {
      // the popup has the keyboard: the page behind gets no key meanwhile
      stop(e);
      if (e.key === 'Tab' && e.ctrlKey && !e.altKey && !e.metaKey) ask({cmd: 'tab-key', by: e.shiftKey ? -1 : 1});
      else if (MOVES[e.key]) ask({cmd: 'tab-move', key: MOVES[e.key]});
      return;
    }
    if (tabHeld && e.ctrlKey && MOVES[e.key]) { stop(e); ask({cmd: 'tab-move', key: MOVES[e.key]}); return; }
    if (deskWords && e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && ALT_WORDS[e.code]) {
      stop(e);
      if (!e.repeat) { hold(ALT_WORDS[e.code] === 'commands'); ask({cmd: 'desk-word', word: ALT_WORDS[e.code]}); }
      return;
    }
    // a key typed while the Desk's box is coming: kept from the page (our own keys above and below still work)
    if (holding() && !(e.ctrlKey && !e.altKey && !e.metaKey && (e.code === 'Backquote' || e.key === 'Tab'))) {
      stop(e);
      if (typed && typed.length < TYPED_MAX && typeof e.key === 'string' && e.key.length === 1 && !e.ctrlKey &&
          !e.altKey && !e.metaKey) typed.push(e.key);      // after Alt+Space: for the Desk's command box
      return;
    }
    if (!e.ctrlKey || e.altKey || e.metaKey) return;
    if (!e.shiftKey && e.code === 'Backquote') {
      stop(e);
      if (!e.repeat) { appHeld = true; hold(false); ask({cmd: 'to-desk'}); }
      return;
    }
    if (e.shiftKey && e.code === 'Backquote' && deskTaken) {   // 1 January 2027: Ctrl+Shift+`, for the Desk
      stop(e);
      if (!e.repeat) { appHeld = true; hold(false); ask({cmd: 'desk-word', word: 'app-previous'}); }
      return;
    }
    if (e.key !== 'Tab') return;
    stop(e);
    tabHeld = true;
    ask({cmd: 'tab-key', by: e.shiftKey ? -1 : 1});
  }, true);
  try {
    if (window === window.top && chrome.runtime && chrome.runtime.onMessage) {
      chrome.runtime.onMessage.addListener((msg, sender) => {
        if (msg && msg.cmd === 'stop' && sender && sender.id === chrome.runtime.id && !sender.tab) window.stop();
        return false;
      });
    }
  } catch (e) { /* a frame of another site: window.top cannot be compared; not the top frame */ }

  window.addEventListener('keyup', (e) => {
    if (!e.isTrusted) return;
    const up = e.key === 'Control' || !e.ctrlKey;
    if (pop || holding()) stop(e);
    if (appHeld && up) { appHeld = false; ask({cmd: 'ctrl-up'}); }
    if ((tabHeld || pop) && up) { tabHeld = false; ask({cmd: 'tab-up'}); }
  }, true);

  // The keyboard went to another window or frame: what was held here is no longer known here. The letters typed after
  // Alt+Space go to the Desk's command box first, if the hold has not ended (once, also when there are none).
  window.addEventListener('blur', () => {
    appHeld = false; tabHeld = false;
    // the keyboard moved into a frame of this same page (the page still has it): not the Desk's box yet, so the
    // letters wait and the hold goes on (review, 28 December 2026)
    let inside = false;
    try { inside = typeof document !== 'undefined' && typeof document.hasFocus === 'function' && document.hasFocus(); }
    catch (e) { inside = false; }
    if (inside && holding()) return;
    const text = typed && holding() ? typed.join('') : null;
    typed = null;
    if (text !== null) ask({cmd: 'typed', text});
    holdUntil = 0;
  });

  // ---------- the popup (top frame only) ----------
  if (window.top !== window) return;

  const NS = 'http://www.w3.org/2000/svg';
  const CSS = `
    .catch{position:fixed;inset:0;background:transparent}
    .box{position:fixed;left:50%;top:72%;transform:translate(-50%,-50%);display:flex;flex-wrap:wrap;justify-content:center;
      gap:8px;max-width:min(92vw,960px);max-height:44vh;overflow:auto;padding:14px;box-sizing:border-box;
      border:1px solid var(--line);border-radius:14px;background:var(--surface);color:var(--text);
      box-shadow:0 18px 60px #10264055;outline:none;font:14px system-ui,"Segoe UI",sans-serif}
    button{display:flex;flex-direction:column;align-items:center;gap:6px;width:96px;padding:10px 6px;margin:0;
      border:2px solid transparent;border-radius:10px;background:transparent;color:inherit;font:inherit;cursor:pointer}
    button[aria-selected=true]{border-color:var(--button);background:var(--hover)}
    .icon{width:32px;height:32px;display:grid;place-items:center;border-radius:8px;overflow:hidden;background:var(--hover);
      font:600 18px/1 system-ui,sans-serif}
    .icon img{width:100%;height:100%;object-fit:contain;background:#fff}
    .icon svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.6}
    .name{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px}`;
  const VAR = /^--[a-zA-Z]{1,20}$/;
  const COLOUR = /^#[0-9a-fA-F]{3,8}$/;
  let before = null;      // what had the keyboard in this page before the popup took it

  function icon(item) {
    const box = document.createElement('span');
    box.className = 'icon';
    if (item.plus) {
      const svg = document.createElementNS(NS, 'svg');
      svg.setAttribute('viewBox', '0 0 20 20');
      svg.setAttribute('aria-hidden', 'true');
      const path = document.createElementNS(NS, 'path');
      path.setAttribute('d', 'M10 2a8 8 0 1 0 0 16a8 8 0 1 0 0-16M2 10h16M10 2c3 3 3 13 0 16M10 2c-3 3-3 13 0 16');
      svg.append(path);
      box.append(svg);
    } else if (typeof item.icon === 'string' && /^data:image\//.test(item.icon)) {
      const img = document.createElement('img');
      img.src = item.icon;
      img.alt = '';
      box.append(img);
    } else {
      box.textContent = (String(item.name || '?').trim().charAt(0) || '?').toUpperCase();
    }
    return box;
  }

  function close() {
    if (!pop) return;
    pop.host.remove();
    pop = null;
    const b = before;
    before = null;
    if (b && b.isConnected && typeof b.focus === 'function') { try { b.focus({preventScroll: true}); } catch (e) { /* gone */ } }
  }

  function draw(msg) {
    if (!Array.isArray(msg.items) || !msg.items.length) { close(); return; }
    if (window.innerHeight < 160) return;     // the strip's row alone: no room (the keys still switch)
    if (!pop) {
      const host = document.createElement('div');
      host.style.cssText = 'all:initial;position:fixed;inset:0;z-index:2147483647';
      const root = host.attachShadow({mode: 'closed'});
      const style = document.createElement('style');
      style.textContent = CSS;
      const catcher = document.createElement('div');
      catcher.className = 'catch';
      catcher.addEventListener('pointerdown', (e) => { if (e.isTrusted) { e.preventDefault(); ask({cmd: 'tab-cancel'}); } });
      const box = document.createElement('div');
      box.className = 'box';
      box.setAttribute('role', 'listbox');
      box.tabIndex = -1;
      root.append(style, catcher, box);
      before = document.activeElement;
      (document.body || document.documentElement).append(host);
      pop = {host, box};
    }
    const colours = msg.colours && typeof msg.colours === 'object' ? msg.colours : {};
    for (const [k, v] of Object.entries(colours)) if (VAR.test(k) && typeof v === 'string' && COLOUR.test(v)) pop.box.style.setProperty(k, v);
    pop.box.replaceChildren();
    msg.items.forEach((item, i) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.tabIndex = -1;
      b.setAttribute('role', 'option');
      b.setAttribute('aria-selected', String(i === msg.at));
      const name = document.createElement('span');
      name.className = 'name';
      name.textContent = String(item.name || '').slice(0, 80);
      b.title = name.textContent;
      b.append(icon(item), name);
      b.addEventListener('pointerdown', (e) => { if (e.isTrusted) { e.preventDefault(); ask({cmd: 'tab-pick', at: i}); } });
      pop.box.append(b);
    });
    pop.box.focus({preventScroll: true});
  }

  const own = location.protocol === 'chrome-extension:';
  let myTab = null;       // our own pages: the tab this page is in (the background names it)
  if (own && chrome.tabs && chrome.tabs.getCurrent) chrome.tabs.getCurrent((t) => { void chrome.runtime.lastError; myTab = t ? t.id : null; });
  chrome.runtime.onMessage.addListener((msg, sender) => {
    if (!msg || msg.type !== 'tabs-popup' || sender.id !== chrome.runtime.id) return false;
    if (own && msg.tab !== myTab) return false;     // our pages hear every message of the background: only ours
    draw(msg);
    return false;
  });
})();
