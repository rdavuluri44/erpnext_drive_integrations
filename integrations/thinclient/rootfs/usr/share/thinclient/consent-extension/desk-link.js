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
//   {source: 'thinclient', type: 'blocked'}  (no address) only when the Desk's can has "blocked"; the Desk shows
//       "That page is not allowed on this thin client." (owner, 25 December 2026).
// A message counts only when it comes from this window (event.source) and from the Desk's origin (event.origin).
// Written with AI assistance (Claude).
(() => {
  const OPEN_LINK_MS = 2000;   // how long the Desk has to answer an open-link
  let can = null;              // what the Desk announced in its hello; null before it
  const waiting = [];          // open-link answers awaited, oldest first
  const post = (msg) => window.postMessage(Object.assign({source: 'thinclient'}, msg), location.origin);

  window.addEventListener('message', (e) => {
    const d = e.data;
    if (e.source !== window || e.origin !== location.origin || !d || typeof d !== 'object' || d.source !== 'desk') return;
    if (d.type === 'hello' && Array.isArray(d.can)) {
      can = d.can.filter((x) => typeof x === 'string').slice(0, 50);
    } else if (d.type === 'open-link' && typeof d.ok === 'boolean') {
      const answer = waiting.shift();
      if (answer) answer(d.ok);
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
      if (!can || !can.includes('open-link') || typeof msg.path !== 'string' || !msg.path.startsWith('/')) {
        reply({ok: false});
        return false;
      }
      let timer = null;
      const answer = (ok) => {
        clearTimeout(timer);
        const i = waiting.indexOf(answer);
        if (i >= 0) waiting.splice(i, 1);
        reply({ok});
      };
      timer = setTimeout(() => answer(false), OPEN_LINK_MS);
      waiting.push(answer);
      post({type: 'open-link', path: msg.path});
      return true;   // the answer comes later
    }
    if (msg.type === 'desk-blocked') {
      const told = !!can && can.includes('blocked');
      if (told) post({type: 'blocked'});
      reply({told});
      return false;
    }
    return false;
  });
})();
