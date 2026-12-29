// 28 December 2026 (tcbox.py): a message box of the Desk is never left behind the Browser window. Runs in the page's
// own world (the manifest's "world": "MAIN"), in every frame, before the page's scripts. It marks each box: "open"
// with its kind just before the box shows, "closed" when it is answered. Nothing of the box's text or the page is
// sent: the kind only. The marks go to box.js (the extension's own world) by events on a private element the two
// scripts share before any script of the page runs (as bluetooth-main.js and bluetooth.js), never by a window message.
// Every browser function used here is kept from before the page's scripts ran and called through the kept
// Reflect.apply, so a page that replaces Function.prototype.call or a prototype's method never sees the element.
//
// - alert, confirm and prompt are wrapped (the page's own calls go on to the browser's, unchanged);
// - "Leave site?": Chromium asks when a trusted "beforeunload" was cancelled (preventDefault, or a non-empty
//   returnValue), or when the window's event handler (window.onbeforeunload, document.body.onbeforeunload,
//   <body onbeforeunload>) returned anything but null or undefined, and only in a frame the person has touched. The
//   handler is called here, in the same event, and its answer given to the event as the browser would; the
//   listeners added with addEventListener are left as they are and seen through preventDefault and returnValue.
//   "closed" comes from a timer that runs only after the question is answered and the page stays (when the page
//   goes, its frame goes, and the extension's background ends the mark with it).
(() => {
  const root = document.documentElement;
  if (!root) return;
  const TAG = 'thinclient-box-link';
  const apply = Reflect.apply;
  const Custom = CustomEvent;
  const dispatch = EventTarget.prototype.dispatchEvent;
  const listen = EventTarget.prototype.addEventListener;
  const stringify = JSON.stringify;
  const toText = String;
  const later = setTimeout;
  const warn = console.warn;
  const keptConsole = console;
  const defineProperty = Object.defineProperty;
  const getDescriptor = Object.getOwnPropertyDescriptor;
  const getPrototypeOf = Object.getPrototypeOf;
  // isTrusted is "unforgeable" (WebIDL [LegacyUnforgeable]): Chromium puts it on each event itself, not on
  // Event.prototype, where a lookup finds nothing (29 December 2026: every "Leave site?" was missed so). Its getter is
  // taken once from an event made here, before the page's scripts; it refuses anything but a real event (a plain
  // object, Object.create(Event.prototype), a Proxy) and answers false for an event a page made. Should it ever be
  // missing, every "beforeunload" counts as the browser's, and the console says so once: a mark too many costs a
  // raise (three a minute at most), a mark missed leaves the Desk behind the Browser (review of 29 December 2026).
  const trustedGet = (() => {
    try {
      const own = getDescriptor(new Event('thinclient-box'), 'isTrusted');
      if (own && typeof own.get === 'function') return own.get;
    } catch (e) { /* none */ }
    const shared = getDescriptor(Event.prototype, 'isTrusted');
    return shared && typeof shared.get === 'function' ? shared.get : null;
  })();
  const preventDefault = Event.prototype.preventDefault;
  const typeOf = (getDescriptor(Event.prototype, 'type') || {}).get || null;
  const phaseOf = (getDescriptor(Event.prototype, 'eventPhase') || {}).get || null;
  const prevented = getDescriptor(Event.prototype, 'defaultPrevented').get;
  const BU = typeof BeforeUnloadEvent === 'function' ? BeforeUnloadEvent.prototype : null;
  const returnValue = BU ? getDescriptor(BU, 'returnValue') : null;
  const activation = navigator.userActivation || null;
  const activatedDesc = activation ? getDescriptor(getPrototypeOf(activation), 'hasBeenActive') : null;
  const activated = activatedDesc ? activatedDesc.get : null;
  // the window's own event handler property (on the window itself, as for every global object's handlers)
  const handlerOf = getDescriptor(window, 'onbeforeunload') || getDescriptor(getPrototypeOf(window), 'onbeforeunload');

  let link = null;
  for (const child of root.children) {
    if (child.localName === TAG) { link = child; break; }
  }
  if (link) link.remove();
  else { link = document.createElement(TAG); root.append(link); }

  function tell(open, kind) {
    try { apply(dispatch, link, [new Custom('thinclient-box', {detail: stringify({open, kind})})]); } catch (e) { /* none */ }
  }

  for (const name of ['alert', 'confirm', 'prompt']) {
    const real = window[name];
    if (typeof real !== 'function') continue;
    const wrapped = {[name](...args) {
      tell(true, name);
      try { return apply(real, this, args); } finally { tell(false, name); }
    }}[name];
    try { defineProperty(window, name, {value: wrapped, writable: true, configurable: true}); } catch (e) { /* none */ }
  }

  // ---------- "Leave site?" ----------
  let toldNoGetter = false;
  function trusted(e) {
    if (!trustedGet) {
      if (!toldNoGetter) {
        toldNoGetter = true;
        try { apply(warn, keptConsole, ['thinclient box: isTrusted cannot be read; every beforeunload counts']); } catch (err) { /* none */ }
      }
      return true;
    }
    try { return apply(trustedGet, e, []) === true; } catch (err) { return false; }
  }
  function touched() {
    try { return activated ? apply(activated, activation, []) === true : true; } catch (err) { return true; }
  }
  let current = null;           // the trusted "beforeunload" being sent now
  let marked = false;           // its "open" was told
  function asks() {
    if (!current || marked) return;
    let yes = false;
    try { yes = apply(prevented, current, []) === true; } catch (err) { /* none */ }
    if (!yes && returnValue) {
      try { yes = toText(apply(returnValue.get, current, [])) !== ''; } catch (err) { /* none */ }
    }
    if (!yes || !touched()) return;
    marked = true;
    tell(true, 'leave');
    later(() => { tell(false, 'leave'); }, 0);
  }
  // the page's own preventDefault and returnValue, on the event being sent: seen at once. The event itself is looked
  // at (the browser's own "beforeunload"), not only the one our listener saw: document.open() takes our listener away
  // with the page's, these stay (review of 29 December 2026). Only while it is being sent (eventPhase not 0): a real
  // "beforeunload" the page kept and cancels later asks nothing (second review of 29 December 2026).
  function adopt(e) {
    if (e === current) return;
    let leaving = false;
    try {
      leaving = !!typeOf && apply(typeOf, e, []) === 'beforeunload' && trusted(e)
        && (!phaseOf || apply(phaseOf, e, []) !== 0);
    } catch (err) { leaving = false; }
    if (!leaving) return;
    current = e;
    marked = false;
    later(() => { if (current === e) current = null; }, 0);
  }
  try {
    defineProperty(Event.prototype, 'preventDefault', {configurable: true, writable: true, value:
      {preventDefault() {
        const out = apply(preventDefault, this, []);
        adopt(this);
        if (this === current) asks();
        return out;
      }}.preventDefault});
  } catch (e) { /* none */ }
  if (returnValue && returnValue.set) {
    try {
      defineProperty(BU, 'returnValue', {configurable: true, enumerable: returnValue.enumerable,
        get: {returnValue() { return apply(returnValue.get, this, []); }}.returnValue,
        set: {returnValue(v) { apply(returnValue.set, this, [v]); adopt(this); if (this === current) asks(); }}.returnValue});
    } catch (e) { /* none */ }
  }
  // the first listener of all (added before any script of the page, and as a capture listener, so a page's own capture
  // listener that calls stopImmediatePropagation() runs after it): the event handler is called here, its answer
  // given to the event as the browser would, and put back after this event
  apply(listen, window, ['beforeunload', (e) => {
    if (!trusted(e)) return;
    current = e;
    marked = false;
    let handler = null;
    try { handler = handlerOf && handlerOf.get ? apply(handlerOf.get, window, []) : null; } catch (err) { handler = null; }
    if (typeof handler === 'function') {
      try { apply(handlerOf.set, window, [null]); } catch (err) { handler = null; }
    }
    if (typeof handler === 'function') {
      later(() => {
        try { if (apply(handlerOf.get, window, []) === null) apply(handlerOf.set, window, [handler]); } catch (err) { /* none */ }
      }, 0);
      let result;
      try { result = apply(handler, window, [e]); } catch (err) { later(() => { throw err; }, 0); }
      if (result !== null && result !== undefined) {
        apply(preventDefault, e, []);
        if (returnValue && returnValue.set) {
          try {
            if (toText(apply(returnValue.get, e, [])) === '') apply(returnValue.set, e, [toText(result)]);
          } catch (err) { /* none */ }
        }
      }
    }
    asks();
    later(() => { if (current === e) current = null; }, 0);
  }, true]);
})();
