// The personal browser's one window (items 177-177c; owner, 28 December 2026: "lets just keep End only"). A page that
// opens a window with a size or "popup" (a sign-in with Google, a bank's payment page) would get a window of its own;
// here window.open is called without those words, so Chromium opens a tab in the same window instead. The tab keeps
// its link to the page that opened it (window.opener, postMessage, window.close), exactly as the window would. Only
// "noopener" and "noreferrer" are kept, so a page that asked for no link gets none. Written with AI assistance
// (Claude Code).
(() => {
  const open = window.open;
  if (typeof open !== 'function' || open.__tcOneWindow) return;
  const KEEP = /^\s*(noopener|noreferrer)\s*(=\s*(yes|1|true))?\s*$/i;
  const asTab = function (url, target, features) {
    const keep = String(features === undefined || features === null ? '' : features).split(',')
      .filter((w) => KEEP.test(w)).map((w) => w.trim()).join(',');
    return keep ? open.call(this, url, target, keep) : (arguments.length > 1 ? open.call(this, url, target) : open.call(this, url));
  };
  Object.defineProperty(asTab, '__tcOneWindow', {value: true});
  try {
    Object.defineProperty(window, 'open', {value: asTab, writable: true, configurable: true, enumerable: true});
  } catch (e) { /* a page that froze window.open keeps it; its windows become tabs through the worker */ }
})();
