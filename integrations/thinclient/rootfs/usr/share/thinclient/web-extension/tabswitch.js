// The tabs popup of the Web window (P198; the owner's points of 28 December 2026, "build all of it, with picture B"): the
// background's half. keys.js reports the keys of every Web window; this keeps the order and the popup's state and tells
// the window that had the keyboard (the top frame of its tab) what to draw. Loaded by background.js (importScripts), in
// the same worker: it reads the strip's state (st, cfg) and opens a tab as a click on the strip does (activate).
//
//   {cmd: 'tab-key', by: 1|-1}   Ctrl+Tab / Ctrl+Shift+Tab: the popup opens (the tab used before the one in front is
//                                marked; with Shift the least recent), or the mark moves on, round the end
//   {cmd: 'tab-move', key}       left / up: the mark back; right / down: on; enter: open the marked tab; cancel (Esc):
//                                close without switching
//   {cmd: 'tab-up'}              Ctrl let go: open the marked tab
//   {cmd: 'tab-pick', at}        a click on a tab: open it
//   {cmd: 'tab-cancel'}          a click beside the box: close without switching
//
// The popup is drawn only after QUICK_MS: a quick press and release opens the tab used before without it showing (the
// Desk's quick Ctrl+` does the same for the apps). Most recently used first: the order of the tabs in front, kept here
// (session storage, `tabsUsed`), then the tabs never in front in the strip's order. A tab is named as the strip names
// it: the site's name from the admin's list; a + tab by its page's host, "New tab" while it has none. The colours are
// the person's (colours.css, resolved here for the look the Desk gave), sent with the items, as the page's own style
// cannot reach a closed shadow root.
// Written with AI assistance (Claude).
const TABS_QUICK_MS = 150;
const tabsPop = {used: [], open: null, timer: 0, css: '', look: null};

chrome.storage.session.get(['tabsUsed', 'look'], (got) => {
  void chrome.runtime.lastError;
  if (got && Array.isArray(got.tabsUsed)) tabsPop.used = got.tabsUsed.filter((s) => typeof s === 'string').slice(0, 50);
  if (got && got.look) tabsPop.look = got.look;
});
if (chrome.storage.onChanged) {
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'session') return;
    if (changes.look) tabsPop.look = changes.look.newValue || null;
    if (changes.st && changes.st.newValue) tabsNoteUsed(changes.st.newValue.active);
  });
}
fetch(chrome.runtime.getURL('colours.css')).then((r) => r.text()).then((t) => { tabsPop.css = t; }).catch(() => {});

function tabsNoteUsed(site) {
  if (!site || typeof site !== 'string') return;
  if (tabsPop.used[0] === site) return;
  tabsPop.used = [site].concat(tabsPop.used.filter((s) => s !== site)).slice(0, 50);
  chrome.storage.session.set({tabsUsed: tabsPop.used});
}

// The open tabs, most recently used first.
function tabsOrder() {
  const open = st.tabs.map((t) => t.site);
  const seen = tabsPop.used.filter((s) => open.includes(s));
  return seen.concat(open.filter((s) => !seen.includes(s)));
}

// The colours of colours.css for a look {colour, dark}, as the browser would resolve them on <html data-colour
// data-theme>: the rules in their order (each more particular than the one before), custom properties only.
function tabsColours(css, look) {
  const colour = look && typeof look.colour === 'string' ? look.colour : '';
  const theme = look && look.dark === true ? 'dark' : 'light';
  const out = {};
  const text = String(css || '').replace(/\/\*[\s\S]*?\*\//g, '');
  for (const [, sel, body] of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const fits = sel.split(',').some((s) => {
      const m = s.trim().match(/^:root((?:\[data-(?:colour|theme)=[a-z]+\])*)$/);
      if (!m) return false;
      return [...m[1].matchAll(/\[data-(colour|theme)=([a-z]+)\]/g)]
        .every(([, k, v]) => (k === 'colour' ? v === colour : v === theme));
    });
    if (!fits) continue;
    for (const decl of body.split(';')) {
      const d = decl.match(/^\s*(--[a-zA-Z]{1,20})\s*:\s*(#[0-9a-fA-F]{3,8})\s*$/);
      if (d) out[d[1]] = d[2];
    }
  }
  return out;
}

function tabsItem(site) {
  const t = st.tabs.find((x) => x.site === site) || {};
  if (t.plus) return {name: t.host || 'New tab', plus: true};
  const s = (cfg.sites || []).find((x) => x.id === site);
  return {name: s ? s.name : site, icon: s && typeof s.icon === 'string' && /^data:image\//.test(s.icon) ? s.icon : null};
}

function tabsTell(where, msg) {
  if (!where) return;
  if (where.own) chrome.runtime.sendMessage(Object.assign({tab: where.tab}, msg), () => void chrome.runtime.lastError);
  else chrome.tabs.sendMessage(where.tab, msg, {frameId: 0}, () => void chrome.runtime.lastError);
}

function tabsPaint() {
  const o = tabsPop.open;
  if (!o) return;
  o.shown = true;
  tabsTell(o.where, {type: 'tabs-popup', items: o.list.map(tabsItem), at: o.at, colours: tabsColours(tabsPop.css, tabsPop.look)});
}

function tabsClose() {
  clearTimeout(tabsPop.timer);
  const o = tabsPop.open;
  tabsPop.open = null;
  if (o && o.shown) tabsTell(o.where, {type: 'tabs-popup', items: null});
}

function tabsFinish(cancel) {
  const o = tabsPop.open;
  tabsClose();
  if (!o || cancel) return;
  const site = o.list[o.at];
  if (site && st.tabs.some((t) => t.site === site)) { activate(site); tabsNoteUsed(site); }
}

// Ctrl+Tab: the first press opens (as the Desk's apps popup: the next after the one in front), the next ones step.
function tabsStep(back, where) {
  const current = st.active || '';
  tabsNoteUsed(current);
  if (!tabsPop.open) {
    const list = tabsOrder();
    const n = list.length;
    if (!n || (n === 1 && list[0] === current)) return;
    const first = list[0] === current ? 1 : 0;
    let at = back ? n - 1 : first % n;
    if (back && list[at] === current && n > 1) at = (at - 1 + n) % n;
    tabsPop.open = {list, at, where, shown: false};
    tabsPop.timer = setTimeout(tabsPaint, TABS_QUICK_MS);
    return;
  }
  const o = tabsPop.open;
  o.at = (o.at + (back ? -1 : 1) + o.list.length) % o.list.length;
  clearTimeout(tabsPop.timer);
  tabsPaint();
}

function tabsWhere(sender) {
  if (!sender || !sender.tab) return null;
  const own = typeof sender.url === 'string' && sender.url.startsWith(chrome.runtime.getURL(''));
  return {tab: sender.tab.id, own};
}

const TABS_CMDS = new Set(['tab-key', 'tab-move', 'tab-up', 'tab-pick', 'tab-cancel']);
chrome.runtime.onMessage.addListener((msg, sender) => {
  if (sender.id !== chrome.runtime.id || !msg || !TABS_CMDS.has(msg.cmd)) return false;
  ready.then(() => {
    const o = tabsPop.open;
    if (msg.cmd === 'tab-key' && (msg.by === 1 || msg.by === -1)) tabsStep(msg.by === -1, tabsWhere(sender));
    else if (!o) return;
    else if (msg.cmd === 'tab-up' || (msg.cmd === 'tab-move' && msg.key === 'enter')) tabsFinish(false);
    else if (msg.cmd === 'tab-cancel' || (msg.cmd === 'tab-move' && msg.key === 'cancel')) tabsFinish(true);
    else if (msg.cmd === 'tab-pick' && Number.isInteger(msg.at) && msg.at >= 0 && msg.at < o.list.length) {
      o.at = msg.at;
      tabsFinish(false);
    } else if (msg.cmd === 'tab-move' && ['left', 'up', 'right', 'down'].includes(msg.key)) {
      o.at = (o.at + (msg.key === 'left' || msg.key === 'up' ? -1 : 1) + o.list.length) % o.list.length;
      clearTimeout(tabsPop.timer);
      tabsPaint();
    }
  });
  return false;
});
