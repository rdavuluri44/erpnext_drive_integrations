// 28 December 2026 (tcbox.py): a message box of the Desk is never left behind the Browser window. Runs in the page's
// own world (the manifest's "world": "MAIN"), in every frame, before the page's scripts. It wraps alert, confirm and
// prompt, and the page's "beforeunload" handlers (the browser's "Leave site?" question), and marks each box: "open"
// with its kind just before the box shows, "closed" when it is answered. Nothing of the box's text or the page is
// sent: the kind only. The marks go to box.js (the extension's own world) by events on a private element the two
// scripts share before any script of the page runs (as bluetooth-main.js and bluetooth.js), never by a window message.
(() => {
  const root = document.documentElement;
  if (!root) return;
  const TAG = 'thinclient-box-link';
  const Custom = CustomEvent;
  const dispatch = EventTarget.prototype.dispatchEvent;
  const listen = EventTarget.prototype.addEventListener;
  const unlisten = EventTarget.prototype.removeEventListener;
  const stringify = JSON.stringify;
  const later = setTimeout;
  const apply = Reflect.apply;

  let link = null;
  for (const child of root.children) {
    if (child.localName === TAG) { link = child; break; }
  }
  if (link) link.remove();
  else { link = document.createElement(TAG); root.append(link); }

  function tell(open, kind) {
    try { dispatch.call(link, new Custom('thinclient-box', {detail: stringify({open, kind})})); } catch (e) { /* none */ }
  }

  for (const name of ['alert', 'confirm', 'prompt']) {
    const real = window[name];
    if (typeof real !== 'function') continue;
    const wrapped = {[name](...args) {
      tell(true, name);
      try { return apply(real, this, args); } finally { tell(false, name); }
    }}[name];
    try { Object.defineProperty(window, name, {value: wrapped, writable: true, configurable: true}); } catch (e) { /* none */ }
  }

  // "Leave site?": Chromium asks when a "beforeunload" handler cancels the event (or a property handler returns text).
  // The mark goes before the question; "closed" comes from a timer that runs only after the question is answered and
  // the page stays (when the page goes, the extension's background ends the mark at the next page).
  function leaveCheck(e, result) {
    if (typeof result === 'string' && e && typeof e.preventDefault === 'function') {
      e.preventDefault();
      try { e.returnValue = result; } catch (err) { /* none */ }
    }
    if (e && e.defaultPrevented) {
      tell(true, 'leave');
      later(() => tell(false, 'leave'), 0);
    }
  }
  const wraps = new WeakMap();
  function wrapHandler(handler) {
    if (typeof handler !== 'function' && !(handler && typeof handler.handleEvent === 'function')) return handler;
    let w = wraps.get(handler);
    if (!w) {
      w = function (e) {
        const result = typeof handler === 'function' ? apply(handler, this, [e]) : handler.handleEvent(e);
        leaveCheck(e, result);
        return result;
      };
      wraps.set(handler, w);
    }
    return w;
  }
  // only the window's own listeners (EventTarget's are left as they are for every other object)
  try {
    Object.defineProperty(window, 'addEventListener', {writable: true, configurable: true, value:
      function addEventListener(type, handler, options) {
        return apply(listen, this, [type, type === 'beforeunload' && this === window ? wrapHandler(handler) : handler,
                                    options]);
      }});
    Object.defineProperty(window, 'removeEventListener', {writable: true, configurable: true, value:
      function removeEventListener(type, handler, options) {
        const h = type === 'beforeunload' && this === window && handler && wraps.has(handler) ? wraps.get(handler)
          : handler;
        return apply(unlisten, this, [type, h, options]);
      }});
  } catch (e) { /* none */ }
  let property = null;
  try {
    Object.defineProperty(window, 'onbeforeunload', {
      configurable: true,
      get: () => property,
      set: (handler) => {
        if (property) unlisten.call(window, 'beforeunload', wraps.get(property) || property);
        property = typeof handler === 'function' ? handler : null;
        if (property) listen.call(window, 'beforeunload', wrapHandler(property));
      },
    });
  } catch (e) { /* none */ }
})();
