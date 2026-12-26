// What to share in a call: a picture and the title of each screen and window. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage, box = document.getElementById('sources');
  if (!wc) return;
  function show(state) {
    box.replaceChildren(...((state && state.items) || []).slice(0, 60).map((item) => {
      const b = document.createElement('button'), img = document.createElement('img'), name = document.createElement('span');
      b.type = 'button';
      b.className = 'tile source';
      name.className = 'tname';
      name.textContent = String(item.title || '').slice(0, 200);
      img.alt = '';
      if (/^data:image\/png;base64,/.test(item.picture || '')) img.src = item.picture;
      b.append(img, name);
      b.addEventListener('click', (e) => { if (e.isTrusted) wc.act('pick', String(item.id)); });
      return b;
    }));
  }
  document.getElementById('close').addEventListener('click', (e) => { if (e.isTrusted) wc.act('close'); });
  addEventListener('keydown', (e) => { if (e.isTrusted && e.key === 'Escape') wc.act('close'); });
  wc.on('state', show);
  Promise.resolve(wc.state()).then(show);
})();
