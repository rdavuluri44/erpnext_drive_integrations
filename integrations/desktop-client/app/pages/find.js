// The find bar: what is typed goes to the app, which finds it in the page in front. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage, box = document.getElementById('text');
  if (!wc) return;
  const say = (what) => (what === 'close' ? wc.act('close') : wc.act(what, box.value));
  box.addEventListener('input', () => say('find'));
  addEventListener('keydown', (e) => {
    if (!e.isTrusted || e.isComposing) return;
    if (e.key === 'Escape') say('close');
    if (e.key === 'Enter' && e.target === box) say(e.shiftKey ? 'find_before' : 'find_next');
  });
  for (const b of document.querySelectorAll('[data-find]')) b.addEventListener('click', (e) => { if (e.isTrusted) say(b.dataset.find); });
  box.focus();
})();
