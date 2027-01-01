// The last copy's screen (P198, 29 December 2026; the same as the Windows client's pages/offline.html, whose screens
// the owner agreed on 24 December 2026 (its guide), and the owner's rule of 29 December 2026: "whatever is done at one place, also
// changes in the other"). Used twice: the cover over the Desk's own page (desk-offline.js, in a closed shadow root) and
// our own page for a Desk that did not load (offline.html). The agreed texts stand here, word for word; the lines come
// from the background (offline.js) and are shown as text only. Written with AI assistance (Claude).
'use strict';
const tcOfflineView = (() => {
  const TEXTS = Object.freeze({
    none: 'No connection. Trying again by itself.',
    inbox: 'No connection. This is the last copy. Deciding needs a connection.',
    tasks: 'No connection. This is the last copy. Changing a task needs a connection.',
  });
  const CSS = [
    '.tc-offline{box-sizing:border-box;min-height:100%;display:flex;flex-direction:column;align-items:center;',
    'justify-content:center;gap:1.2em;padding:5vh 5vw;background:#f3f4f6;color:#333;font:18px/1.5 sans-serif}',
    '.tc-offline section{width:min(46em,100%)}',
    '.tc-offline p{margin:0 0 .6em;text-align:center}',
    '.tc-offline ul{list-style:none;margin:0;padding:0;max-height:36vh;overflow:auto}',
    '.tc-offline li{background:#fff;border-radius:8px;padding:.5em .9em;margin:0 0 .4em;box-shadow:0 1px 3px rgba(0,0,0,.08)}',
    '.tc-offline li b{display:block;font-weight:600}',
    '.tc-offline li span{display:block;font-size:.85em;color:#555}',
  ].join('');
  // What a line may show: no control or direction characters, at most this long (the Windows client's pages.js).
  const clean = (v, most) => (typeof v === 'string' ? v : '').replace(/[\u0000-\u001f\u007f\u200e\u200f\u202a-\u202e\u2066-\u2069]+/g, ' ')
    .trim().slice(0, most);
  function rows(list) {
    return (Array.isArray(list) ? list.slice(0, 50) : []).map((v) => {
      const title = clean(v && v.title, 200);
      if (!title) return null;
      const li = document.createElement('li'), b = document.createElement('b');
      b.textContent = title;
      li.append(b);
      const detail = clean(v.detail, 200);
      if (detail) { const s = document.createElement('span'); s.textContent = detail; li.append(s); }
      return li;
    }).filter(Boolean);
  }
  function text(words, status) {
    const p = document.createElement('p');
    p.textContent = words;
    if (status) p.setAttribute('role', 'status');
    return p;
  }
  // root: an element of class tc-offline; items: {inbox, tasks} (lists of {title, detail}).
  function fill(root, items) {
    const given = items && typeof items === 'object' ? items : {};
    const inbox = rows(given.inbox), tasks = rows(given.tasks);
    root.replaceChildren();
    if (!inbox.length && !tasks.length) { root.append(text(TEXTS.none, true)); return; }
    for (const [words, list] of [[TEXTS.inbox, inbox], [TEXTS.tasks, tasks]]) {
      if (!list.length) continue;
      const section = document.createElement('section'), ul = document.createElement('ul');
      ul.append(...list);
      section.append(text(words, false), ul);
      root.append(section);
    }
  }
  return Object.freeze({TEXTS, CSS, fill});
})();
