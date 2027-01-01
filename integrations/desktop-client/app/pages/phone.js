// The sign-in with two characters from the phone (P422): the line, the field while a phone is near, and its time. The app says what is so; the second
// character sends both. Written with AI assistance (Claude).
'use strict';
(() => {
  const wc = window.wcPage, $ = (id) => document.getElementById(id), field = $('field'), time = $('time'), bar = time.firstElementChild;
  let code = '', id = '', sent = false, pressed = {};
  const clean = (t) => t.toUpperCase().replace(/[^2-9A-HJKMNP-Z]/g, '').slice(0, 2);

  field.addEventListener('input', (e) => {
    const t = clean(field.value);
    if (t !== field.value) field.value = t;
    if (!e.isTrusted || sent || code !== 'type' || t.length < 2) return;
    sent = field.readOnly = true;
    wc.act('typed', t);
  });
  for (const [b, name] of [['again', 'press'], ['qr', 'qr']]) $(b).addEventListener('click', (e) => {
    if (!e.isTrusted || performance.now() < (pressed[name] || 0)) return;
    pressed[name] = performance.now() + 3000;      // one press, one word, until the app says something new; the other button is free
    wc.act(name);
  });

  function show(s) {
    s = s && typeof s === 'object' ? s : {};
    const anew = s.code === 'type' && (code !== 'type' || id !== s.id);
    pressed = {};
    code = String(s.code || 'rest');
    id = String(s.id || '');
    const open = code === 'type' || code === 'busy';
    // Plain text, and a button only while this PC is quiet: a press ends that.
    const quiet = s.quiet === true && !open;
    $('line').hidden = s.hears !== true || quiet;
    $('again').hidden = s.hears !== true || !quiet;
    field.hidden = time.hidden = !open;
    for (const name of ['wrong', 'failed']) $(name).hidden = code !== name;
    $('qr').hidden = code === 'busy';
    if (anew || !open) { field.value = ''; sent = field.readOnly = false; }
    time.classList.toggle('busy', code === 'busy');
    for (const a of bar.getAnimations()) if (!(a instanceof CSSAnimation)) a.cancel();
    if (code === 'type') {
      // The bar runs from what is left of the 15 seconds to nothing.
      const left = Math.min(15, Math.max(0, Number(s.left) || 0));
      bar.animate([{transform: `scaleX(${left / 15})`}, {transform: 'scaleX(0)'}], {duration: left * 1000, fill: 'forwards'});
      if (anew) field.focus();
    }
  }
  const read = () => Promise.resolve(wc && wc.state()).then(show, () => {});
  if (wc) wc.on('state', read);
  read();
})();
