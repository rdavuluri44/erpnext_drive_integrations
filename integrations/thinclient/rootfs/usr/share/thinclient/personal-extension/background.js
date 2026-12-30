// The personal browser's one window (items 177-177c; owner, 28 December 2026). Every tab that lands in another normal
// window (a link opened in a new window, a tab dragged out of the strip, a page's window that open-as-tab.js did not
// catch) is moved into the first window and shown there. Moving a tab keeps its page, so window.opener and
// postMessage keep working. A popup-type window cannot be moved by an extension (chrome.tabs.move: "normal" windows
// only): it stays a window, and the thin client places it over the first window, the whole screen, under End.
// Written with AI assistance (Claude Code).
let timer = null;

function later() {
  clearTimeout(timer);
  timer = setTimeout(merge, 150);
}

async function merge() {
  let all;
  try {
    all = await chrome.windows.getAll({populate: true, windowTypes: ['normal']});
  } catch (e) {
    return;
  }
  if (all.length < 2) return;
  all.sort((a, b) => a.id - b.id);
  const first = all[0];
  let show = null;
  for (const w of all.slice(1)) {
    for (const t of w.tabs || []) {
      try {
        await chrome.tabs.move(t.id, {windowId: first.id, index: -1});
        if (t.active) show = t.id;
      } catch (e) {
        later();            // a tab being dragged cannot move yet: try again
      }
    }
  }
  if (show !== null) {
    try {
      await chrome.tabs.update(show, {active: true});
      await chrome.windows.update(first.id, {focused: true});
    } catch (e) { /* the tab went meanwhile */ }
  }
}

chrome.windows.onCreated.addListener(later);
chrome.tabs.onCreated.addListener(later);
chrome.tabs.onAttached.addListener(later);
chrome.runtime.onStartup.addListener(later);
