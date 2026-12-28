// The consent prompt and the strip (P194; "Get help", owner, 26 December 2026, CONTRACT section 17), drawn over the page
// in a closed shadow root by this extension, never by the Desk's page. Allow, Decline and End now count only for a real
// click by the person (event.isTrusted); a page's own script cannot press them. A page's script that removes our element
// or changes its style gets it back at once, and while something is shown it stays the page's last element (a
// MutationObserver), so the page cannot hide them either.
// The texts are the owner's of 26 December 2026, with the ERP's helper name ("who"); nothing else is shown here. The Desk
// draws the rest ("ended", "connection lost" and so on).
(() => {
  const HOST_STYLE = 'all:initial;position:fixed;z-index:2147483647;inset:0;pointer-events:none';
  const host = document.createElement('div');
  host.style.cssText = HOST_STYLE;
  const hostStyle = host.style.cssText;   // as the browser writes it back, so a reset makes no endless round
  const root = host.attachShadow({mode: 'closed'});
  let box = null;
  let strip = null;   // the strip's text, while a view runs, to switch it when the page is covered or shown
  let helper = '';
  const css = `
    .wrap{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.45);pointer-events:auto;font:18px sans-serif}
    .card{background:#fff;color:#111;border-radius:12px;padding:28px 32px;max-width:520px;box-shadow:0 8px 30px rgba(0,0,0,.35)}
    .card p{margin:0 0 20px;line-height:1.4}
    button{font:inherit;padding:10px 22px;border-radius:8px;border:0;margin-right:12px;cursor:pointer}
    .yes{background:#1a7f37;color:#fff}.no{background:#d0d7de;color:#111}.stop{background:#cf222e;color:#fff}
    .bar{position:fixed;top:0;left:0;right:0;background:#cf222e;color:#fff;padding:8px 16px;display:flex;align-items:center;justify-content:space-between;pointer-events:auto;font:16px sans-serif}`;
  const parent = () => document.body || document.documentElement;
  function front() { if (host.parentNode !== parent() || parent().lastElementChild !== host) parent().append(host); }
  const name = (who) => (typeof who === 'string' ? who.trim().slice(0, 140) : '');
  function clear() { if (box) { box.remove(); box = null; } strip = null; }
  function button(cls, text, onPress) {
    const b = document.createElement('button');
    b.className = cls; b.textContent = text;
    b.addEventListener('click', (e) => { if (e.isTrusted) onPress(); });
    return b;
  }
  function ask(msg) {
    clear();
    box = document.createElement('div'); box.className = 'wrap';
    const card = document.createElement('div'); card.className = 'card';
    const p = document.createElement('p');
    p.textContent = `${name(msg.who)} wants to help you and asks to see this window. ` +
                    'Nothing is shown unless you allow it. You can end it at any time.';
    const answer = (a) => { chrome.runtime.sendMessage({type: 'answer', id: msg.id, answer: a}); clear(); };
    card.append(p, button('yes', 'Allow', () => answer('accept')), button('no', 'Decline', () => answer('decline')));
    box.append(card); root.append(box); front();
  }
  function stripText(covered) {
    return covered ? `${helper} can't see this page.` : `${helper} is seeing this window.`;
  }
  function banner(msg) {
    clear();
    helper = name(msg.who);
    box = document.createElement('div'); box.className = 'bar';
    strip = document.createElement('span'); strip.textContent = stripText(msg.covered === true);
    box.append(strip, button('stop', 'End now', () => chrome.runtime.sendMessage({type: 'end'})));
    root.append(box); front();
  }
  function show(msg) {
    if (!msg) return;
    if (msg.type === 'request') ask(msg);
    else if (msg.type === 'active') banner(msg);
    else if (msg.type === 'strip' && strip && typeof msg.covered === 'boolean') strip.textContent = stripText(msg.covered);
    else if (msg.type === 'ended' || msg.type === 'withdrawn') clear();
  }
  const style = document.createElement('style'); style.textContent = css; root.append(style);
  // The person's colours (P198; colours.js, set by desk-look.js in the Desk's own page; the default anywhere else): the
  // question's card and Decline. Allow, End now and the strip keep their green and red.
  const paint = document.createElement('style'); root.append(paint);
  const dress = () => { const c = tcLook.values(); paint.textContent = `.card{background:${c.surface};color:${c.text}}` +
    `.no{background:${c.hover};color:${c.text};box-shadow:inset 0 0 0 1px ${c.edge}}`; };
  dress();
  tcLook.on(dress);
  parent().append(host);
  // A page's script cannot take the prompt or the strip away: removed, it is put back; its style changed, it is reset.
  // (Every Chromium has MutationObserver; the check only keeps the script running in the tests' smaller fake pages.)
  if (typeof MutationObserver === 'function') new MutationObserver(() => {
    if (host.style.cssText !== hostStyle) host.style.cssText = HOST_STYLE;
    if (host.hidden) host.hidden = false;
    if (host.className) host.className = '';
    // put back, and while something is shown kept last, so an element the page adds later is not drawn over it
    if (!host.isConnected || host.parentNode !== parent()) parent().append(host);
    else if (box) front();
  }).observe(document.documentElement, {childList: true, subtree: true, attributes: true, attributeFilter: ['style', 'hidden', 'class']});
  chrome.runtime.onMessage.addListener((msg) => show(msg));
  chrome.runtime.sendMessage({type: 'hello'}, (msg) => { void chrome.runtime.lastError; show(msg); });
})();

// P219: the Web app's token, for the Desk's own page (the background gives it to the Desk's origin only). It reaches
// the page through web-token.js, which runs in the page's own world and sets window.thinclientWebToken.
chrome.runtime.sendMessage({type: 'web-token'}, (reply) => {
  void chrome.runtime.lastError;
  if (reply && typeof reply.token === 'string') {
    window.postMessage({type: 'thinclient-web-token', token: reply.token}, location.origin);
  }
});

// 20 December 2026 (owner: "pl move that to within user menu. Also add TS ver. in user menu"): the desk's number and
// the thin client's short number, for the Desk's own page (the background answers the Desk's origin only). They reach
// the page through web-token.js, as the token does: window.thinclientInfo = {tc_desk, tc_version}, and the event
// "thinclient-info".
// Asked again until answered (23 December 2026: a desk's first start showed no calculator, clock or version until the
// desk restarted; the page had asked once, before the extension had its helper or the Desk's address). The background
// answers {retry: true} while it cannot answer yet, and nothing (null) to a page that is not the Desk, which then stops
// asking. No answer at all (the background was restarting) is asked again too. The waits grow from 1 s to 15 s.
(function askInfo(wait) {
  let done = false;
  const again = () => {
    if (done) return;
    done = true;
    setTimeout(() => askInfo(Math.min(wait * 2, 15000)), wait);
  };
  const timer = setTimeout(again, 10000);   // no answer within 10 s: ask again
  chrome.runtime.sendMessage({type: 'tc-info'}, (reply) => {
    const failed = !!chrome.runtime.lastError;
    if (done) return;
    clearTimeout(timer);
    if (reply && typeof reply.tc_desk === 'string' && typeof reply.tc_version === 'string') {
      done = true;
      const info = {type: 'thinclient-info', tc_desk: reply.tc_desk, tc_version: reply.tc_version};
      if (Array.isArray(reply.can)) info.can = reply.can;   // P198: an older image sends none
      window.postMessage(info, location.origin);
      return;
    }
    if (failed || (reply && reply.retry === true)) { again(); return; }
    done = true;   // null: not the Desk's page
  });
})(1000);

// 22 December 2026 (owner: "give speaker icon to left of time / with dropdown volume ctrl with zero as mute"): the Desk
// page asks for the sound level, or sets it, with window.postMessage({type: 'thinclient-volume-ask', id, level?}); the
// answer comes back the same way as {type: 'thinclient-volume', id, ok, available, level}. Only messages the page posts
// to itself are taken, and the background answers the Desk's own origin only (as the token).
window.addEventListener('message', (e) => {
  const d = e.data;
  if (e.source !== window || !d || d.type !== 'thinclient-volume-ask' || typeof d.id !== 'string' || d.id.length > 64) return;
  const ask = Number.isInteger(d.level) && d.level >= 0 && d.level <= 100 ? {type: 'volume', level: d.level} : {type: 'volume'};
  chrome.runtime.sendMessage(ask, (reply) => {
    void chrome.runtime.lastError;
    const ok = !!(reply && reply.ok === true);
    const level = ok && Number.isInteger(reply.level) ? reply.level : 0;
    window.postMessage({type: 'thinclient-volume', id: d.id, ok, available: ok && reply.available === true, level},
                       location.origin);
  });
});

// P198 (agreed with the Desk's team, 25 December 2026): Lock and Switch off in the person's menu. The Desk page posts
// window.postMessage({type: 'thinclient-lock-ask' | 'thinclient-switch-off-ask', id}); the answer comes back as
// {type: 'thinclient-lock' | 'thinclient-switch-off', id, ok, error?} (error: not-signed-in, other-desk-signed-in, busy,
// kept-on, failed). Only messages the page posts to itself are taken; the background answers the Desk's origin only.
window.addEventListener('message', (e) => {
  const d = e.data;
  if (e.source !== window || !d || typeof d.id !== 'string' || d.id.length > 64) return;
  const kind = d.type === 'thinclient-lock-ask' ? 'lock' : d.type === 'thinclient-switch-off-ask' ? 'switch-off' : '';
  if (!kind) return;
  chrome.runtime.sendMessage({type: kind}, (reply) => {
    void chrome.runtime.lastError;
    if (!reply) return;   // not the Desk's page: no answer
    const out = {type: 'thinclient-' + kind, id: d.id, ok: reply.ok === true};
    if (!out.ok) out.error = typeof reply.error === 'string' ? reply.error : 'failed';
    window.postMessage(out, location.origin);
  });
});

// 28 December 2026 (the Windows client's interface line 3; tcabove.py): a Desk popup over the Web window without the
// flip. The Desk page posts window.postMessage({type: 'thinclient-over-ask', id, on: true, box: {x, y, width, height}})
// (the popup's box in CSS pixels of the page, before it opens the popup's window) or {type: 'thinclient-over-ask', id,
// on: false}; the answer comes back as {type: 'thinclient-over', id, ok: true} or {..., ok: false, code: 'not_now'}.
// The box goes on in the screen's pixels (times devicePixelRatio), as the Desk bar's height does. Only messages the page
// posts to itself are taken; the background answers the Desk's origin and top frame only.
window.addEventListener('message', (e) => {
  const d = e.data;
  if (e.source !== window || !d || d.type !== 'thinclient-over-ask' || typeof d.id !== 'string' || d.id.length > 64 ||
      typeof d.on !== 'boolean') return;
  const answer = (ok) => window.postMessage(ok ? {type: 'thinclient-over', id: d.id, ok: true}
                                               : {type: 'thinclient-over', id: d.id, ok: false, code: 'not_now'}, location.origin);
  let ask = {type: 'over', on: false};
  if (d.on) {
    const b = d.box || {};
    const ratio = window.devicePixelRatio || 1;
    const px = (v) => (typeof v === 'number' && Number.isFinite(v) ? Math.round(v * ratio) : NaN);
    const box = [px(b.x), px(b.y), px(b.width), px(b.height)];
    if (!box.every(Number.isSafeInteger) || box[2] < 1 || box[3] < 1) { answer(false); return; }
    ask = {type: 'over', on: true, box};
  }
  chrome.runtime.sendMessage(ask, (reply) => {
    void chrome.runtime.lastError;
    if (!reply) return;   // not the Desk's page: no answer
    answer(reply.ok === true);
  });
});

// The session lock (owner, 22 December 2026, Table 6: "Locked. <first name> is signed in."): the full name the Desk shows
// on its user button and the Desk's user, for the lock screen. The background passes them on for the Desk's own page
// only (its origin), to thinclient-lock through the helper.
(() => {
  const button = document.getElementById('ph-user');
  let data = null;
  try { data = JSON.parse((document.getElementById('ph-tc-data') || {}).textContent || 'null'); } catch (e) { data = null; }
  const name = button && typeof button.title === 'string' ? button.title.trim() : '';
  const user = data && typeof data.user === 'string' ? data.user.trim() : '';
  if (name && user) {
    chrome.runtime.sendMessage({type: 'tc-name', name: name.slice(0, 140), user: user.slice(0, 254)},
      () => void chrome.runtime.lastError);
  }
})();
