// P198 (owner, 25 December 2026: links to our own pages open in the running Desk, without a reload; a page the thin
// client may not open is closed and the Desk says so). Runs in the top frame of every page at document start; it acts
// only in the Desk's own page (the background says which origin that is, and addresses only the Desk's tab).
//
// The Desk and this script greet each other on the page's own window, so the order they load in does not matter:
//   the Desk posts      {source: 'desk', type: 'hello', can: [...]}   at load, and as its answer to ours;
//   this script posts   {source: 'thinclient', type: 'hello'}         once, when the background confirms the Desk.
// Then, asked by the background:
//   {source: 'thinclient', type: 'open-link', path: '/desk/...'}  only when the Desk's can has "open-link"; the Desk
//       answers {source: 'desk', type: 'open-link', ok: true|false}. ok:false, no answer within OPEN_LINK_MS, or no
//       "open-link" in can: the background loads the address the old way (a reload of the Desk);
//   {source: 'thinclient', type: 'open-link', site: 'https://files.example.com', path: '/f/123'}  the same for a link
//       to another of our own sites (CONTRACT section 10): site is its exact origin. Here an answered ok:false means no
//       app of this person shows it, and the background closes the window; no answer or no "open-link": it stays.
// The background gets {ok, answered}: answered is true only when the Desk itself answered.
//   {source: 'thinclient', type: 'blocked'}  (no address) only when the Desk's can has "blocked"; the Desk shows
//       "That page is not allowed on this thin client." (owner, 25 December 2026).
//   P374 (CONTRACT section 16), from the Web window: {type: 'blocked', host} (the host name only, never a path), when
//       the Desk's can has "blocked"; {type: 'upload-off', site}, {type: 'download-off', site} and
//       {type: 'uploaded', site, name, size} and {type: 'download', site, name, size} (a finished download a site may
//       make; the Desk records it), each only when the Desk's can has its type. The Desk shows the texts.
//       A "blocked" the background marks extra (a page that went back, a site's second window, a page's new window: the
//       cases today's Desk was never told of) is posted only when the Desk's can has "upload-off", so a Desk from before
//       P374 shows exactly what it showed before (coordinator, 26 December 2026). Posted without the mark.
//   28 December 2026 (P198; the Windows client's CONTRACT lines 1 and 2 of that day): {source: 'thinclient', type: 'key',
//       key} with key "app-next" (Ctrl+` in the Web window, which the thin client has just hidden), "ctrl-up" (Ctrl let go
//       after Ctrl+` or Ctrl+Tab, whatever page had the keyboard) or, for the arrows, Enter and Esc with Ctrl held
//       meanwhile, "left", "right", "up", "down", "enter", "cancel"; each only when the Desk's can has "keys-1228". When
//       it has, this script tells the background, which then takes those keys from the pages (ctrl-words.js). With the
//       same capability, "commands" (Alt+Space in the Web window) and "home" (Alt+Home there): the Web window's
//       extension takes them from the sites only then (desk-over {keys} below). With the same capability,
//       {source: 'thinclient', type: 'typed', text}: the letters typed in the Web window after Alt+Space before the
//       Desk's box had the keyboard (CONTRACT section 9, "Between the key and the box"), in order, 0 to TYPED_MAX
//       characters without control characters, for the Desk's command box: one for each Alt+Space, text '' when none.
//       A Desk that does not know the type ignores it.
//   28 December 2026 (tcabove.py): when the Desk's hello names "over-1228" (it shows its popups over the Web window in a
//       window of their own, asking first), this script tells the background, so Ctrl+` in the Web window no longer
//       hides it: the Desk decides (a popup over it, or another app). Told at every hello, so a Desk without it is told
//       false. The same message says whether the hello named "keys-1228" ({keys}), for the Web window's Alt keys.
//   P369 steps 3-5 (the Desk's tabs; agreed with the Desk side for this build, 28 December 2026): when the Desk's hello
//       names "tab-keys-1228", this script tells the background ({tabs: true} with desk-can), which then takes Ctrl+Tab
//       and Ctrl+Shift+Tab in this tab's frames (ctrl-words.js); the Desk gets {source: 'thinclient', type: 'key', key}
//       with key "tab-next" or "tab-previous", once per press, only while its can has "tab-keys-1228". Then "ctrl-up"
//       and the words as after "app-next". A Desk without it keeps its Ctrl+Tab in the pages as before. When the
//       background starts again it asks for {source: 'thinclient', type: 'hello'} once more (desk-hello-again), so the
//       Desk's hello tells it anew; until then no page takes the key.
// A Desk that does not answer (owner, 1 January 2027; tcfrozen.py; CONTRACT section 9): when the Desk's hello names
//   "key-taken", "app-next" and "app-previous" go with an id and where they were pressed: {source: 'thinclient', type:
//   'key', key, id, front}, front "desk" or "browser". The Desk answers each id with {source: 'desk', type: 'key-taken',
//   id} from its own page (this window, its origin; this script runs in the top frame only), which goes to the
//   background only for an id sent from here (the last SENT_MAX). Without "key-taken", no id is sent, as before, and
//   "app-previous" is not told.
// A message counts only when it comes from this window (event.source) and from the Desk's origin (event.origin).
// Written with AI assistance (Claude).
(() => {
  const OPEN_LINK_MS = 2000;   // how long the Desk has to answer an open-link
  // 28 December 2026 (commands, home: Alt+Space, Alt+Home in the Web window)
  const CTRL_WORDS = ['app-next', 'ctrl-up', 'left', 'right', 'up', 'down', 'enter', 'cancel', 'commands', 'home',
                      'app-previous'];
  // 1 January 2027: the keys that go with an id, and the ids sent and not yet answered (oldest first)
  const KEY_WORDS = ['app-next', 'app-previous'];
  const FRONTS = ['desk', 'browser'];
  const ID = /^[A-Za-z0-9-]{1,64}$/;
  const SENT_MAX = 64;
  const sent = [];
  const TAB_WORDS = ['tab-next', 'tab-previous'];   // P369: only while the Desk's can has "tab-keys-1228"
  const TYPED_MAX = 100;       // 28 December 2026: the letters typed after Alt+Space in the Web window
  const typedOk = (text) => typeof text === 'string' && text.length <= TYPED_MAX &&
    !/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/.test(text);
  let can = null;              // what the Desk announced in its hello; null before it
  const waiting = [];          // open-link answers awaited, oldest first
  const post = (msg) => window.postMessage(Object.assign({source: 'thinclient'}, msg), location.origin);
  // P374: only the agreed fields of the Web window's messages (the background checked them already).
  const FIELDS = {'blocked': ['host'], 'upload-off': ['site'], 'download-off': ['site'], 'uploaded': ['site', 'name', 'size'],
                  'download': ['site', 'name', 'size']};
  const webInfo = (info) => {
    if (!info || typeof info !== 'object' || !Object.prototype.hasOwnProperty.call(FIELDS, info.type)) return null;
    const out = {type: info.type};
    for (const k of FIELDS[info.type]) {
      if (info[k] === undefined || info[k] === null || info[k] === '') return null;
      out[k] = info[k];
    }
    return out;
  };

  window.addEventListener('message', (e) => {
    const d = e.data;
    if (e.source !== window || e.origin !== location.origin || !d || typeof d !== 'object' || d.source !== 'desk') return;
    if (d.type === 'hello' && Array.isArray(d.can)) {
      can = d.can.filter((x) => typeof x === 'string').slice(0, 50);
      chrome.runtime.sendMessage({type: 'desk-can', words: can.includes('keys-1228'), tabs: can.includes('tab-keys-1228')},
                                 () => void chrome.runtime.lastError);
      chrome.runtime.sendMessage({type: 'desk-over', on: can.includes('over-1228'), keys: can.includes('keys-1228')},
                                 () => void chrome.runtime.lastError);
      chrome.runtime.sendMessage({type: 'desk-taken', taken: can.includes('key-taken')},
                                 () => void chrome.runtime.lastError);
    } else if (d.type === 'key-taken' && typeof d.id === 'string' && sent.includes(d.id)) {
      sent.splice(sent.indexOf(d.id), 1);
      chrome.runtime.sendMessage({type: 'key-taken', id: d.id}, () => void chrome.runtime.lastError);
    } else if (d.type === 'open-link' && typeof d.ok === 'boolean') {
      const answer = waiting.shift();
      if (answer) answer(d.ok, true);
    }
  });

  // Our hello, once, and only in the Desk's own page (other sites learn nothing about the thin client).
  chrome.runtime.sendMessage({type: 'is-desk'}, (reply) => {
    void chrome.runtime.lastError;
    if (reply && reply.desk === true && reply.origin === location.origin) post({type: 'hello'});
  });

  chrome.runtime.onMessage.addListener((msg, sender, reply) => {
    if (!msg || sender.id !== chrome.runtime.id || typeof msg.origin !== 'string' || msg.origin !== location.origin) return false;
    if (msg.type === 'desk-open-link') {
      const siteOk = msg.site === undefined ||
        (typeof msg.site === 'string' && /^https:\/\/[a-z0-9.-]{1,253}(:[0-9]{1,5})?$/.test(msg.site));
      if (!can || !can.includes('open-link') || !siteOk || typeof msg.path !== 'string' || !msg.path.startsWith('/') ||
          msg.path.startsWith('//')) {
        reply({ok: false, answered: false});
        return false;
      }
      let timer = null;
      const answer = (ok, answered) => {
        clearTimeout(timer);
        const i = waiting.indexOf(answer);
        if (i >= 0) waiting.splice(i, 1);
        reply({ok, answered});
      };
      timer = setTimeout(() => answer(false, false), OPEN_LINK_MS);
      waiting.push(answer);
      post(msg.site === undefined ? {type: 'open-link', path: msg.path} : {type: 'open-link', site: msg.site, path: msg.path});
      return true;   // the answer comes later
    }
    if (msg.type === 'desk-key') {
      const taken = !!can && can.includes('key-taken');
      if (taken && KEY_WORDS.includes(msg.key) && typeof msg.id === 'string' && ID.test(msg.id) &&
          (msg.front === undefined || FRONTS.includes(msg.front))) {
        sent.push(msg.id);
        if (sent.length > SENT_MAX) sent.shift();
        post({type: 'key', key: msg.key, id: msg.id, front: msg.front || 'browser'});
      } else if (msg.key === 'app-previous') {
        // only with an id, to a Desk that answers key-taken
      } else if (can && can.includes('keys-1228') && CTRL_WORDS.includes(msg.key)) post({type: 'key', key: msg.key});
      else if (can && can.includes('tab-keys-1228') && TAB_WORDS.includes(msg.key)) post({type: 'key', key: msg.key});
      return false;
    }
    if (msg.type === 'desk-hello-again') {   // the background started again and forgot what the Desk said
      post({type: 'hello'});
      return false;
    }
    if (msg.type === 'desk-typed') {
      if (can && can.includes('keys-1228') && typedOk(msg.text)) post({type: 'typed', text: msg.text});
      return false;
    }
    if (msg.type === 'desk-blocked') {
      const info = webInfo(msg.info);
      const extra = !!info && info.type === 'blocked' && msg.info.extra === true;
      const told = !!can && can.includes(extra ? 'upload-off' : (info ? info.type : 'blocked'));
      if (told) post(info || {type: 'blocked'});
      reply({told});
      return false;
    }
    return false;
  });
})();
