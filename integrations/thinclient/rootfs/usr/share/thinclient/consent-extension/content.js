// The consent prompt and the banner (P194), drawn over the page in a closed shadow root. Accept, Decline and
// End now count only for a real click by the person (event.isTrusted); a page's own script cannot press them.
(() => {
  const host = document.createElement('div');
  host.style.cssText = 'all:initial;position:fixed;z-index:2147483647;inset:0;pointer-events:none';
  const root = host.attachShadow({mode: 'closed'});
  let box = null;
  const css = `
    .wrap{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;background:rgba(0,0,0,.45);pointer-events:auto;font:18px sans-serif}
    .card{background:#fff;color:#111;border-radius:12px;padding:28px 32px;max-width:520px;box-shadow:0 8px 30px rgba(0,0,0,.35)}
    .card h2{margin:0 0 10px;font-size:24px}.card p{margin:0 0 20px;line-height:1.4}
    button{font:inherit;padding:10px 22px;border-radius:8px;border:0;margin-right:12px;cursor:pointer}
    .yes{background:#1a7f37;color:#fff}.no{background:#d0d7de;color:#111}.stop{background:#cf222e;color:#fff}
    .bar{position:fixed;top:0;left:0;right:0;background:#cf222e;color:#fff;padding:8px 16px;display:flex;align-items:center;justify-content:space-between;pointer-events:auto;font:16px sans-serif}`;
  function clear() { if (box) { box.remove(); box = null; } }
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
    const h = document.createElement('h2'); h.textContent = 'Support wants to see your screen';
    const p = document.createElement('p');
    p.textContent = `${msg.who} asks to see this screen (${msg.device}). Nothing is shown unless you accept. You can end it at any time.`;
    const answer = (a) => { chrome.runtime.sendMessage({type: 'answer', id: msg.id, answer: a}); clear(); };
    card.append(h, p, button('yes', 'Accept', () => answer('accept')), button('no', 'Decline', () => answer('decline')));
    box.append(card); root.append(box);
  }
  function banner(msg) {
    clear();
    box = document.createElement('div'); box.className = 'bar';
    const t = document.createElement('span'); t.textContent = `Support (${msg.who}) is seeing your screen.`;
    box.append(t, button('stop', 'End now', () => chrome.runtime.sendMessage({type: 'end'})));
    root.append(box);
  }
  function show(msg) {
    if (!msg) return;
    if (msg.type === 'request') ask(msg);
    else if (msg.type === 'active') banner(msg);
    else if (msg.type === 'ended' || msg.type === 'withdrawn') clear();
  }
  const style = document.createElement('style'); style.textContent = css; root.append(style);
  (document.body || document.documentElement).append(host);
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
