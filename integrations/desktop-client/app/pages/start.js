// The start page: "Starting", after 8 seconds "Waiting for the network". The logo comes together from thin lines, then
// they go over it again, the other way each time, as on the thin client. Written with AI assistance (Claude).
'use strict';
(() => {
  const message = document.getElementById('message');
  setTimeout(() => { message.textContent = 'Waiting for the network'; }, 8000);

  const LINES = 60, STEP = 4000 / LINES, REST = 1200;
  const box = document.getElementById('logo'), img = box.querySelector('img');
  function lines() {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches || !img.naturalWidth) return;
    const w = img.clientWidth, h = img.clientHeight, left = img.offsetLeft, top = img.offsetTop, all = [];
    img.style.visibility = 'hidden';
    box.classList.add('lines');
    for (let i = 0; i < LINES; i++) {
      const d = document.createElement('div');
      Object.assign(d.style, {left: left + i * w / LINES + 'px', top: top + 'px', width: Math.ceil(w / LINES) + 1 + 'px',
        height: h + 'px', backgroundImage: 'url("logo.svg")', backgroundSize: w + 'px ' + h + 'px',
        backgroundPosition: -i * w / LINES + 'px 0'});
      box.append(d);
      all.push(d);
      setTimeout(() => d.classList.add('in'), 200 + i * STEP);
    }
    setTimeout(() => sweep(all, 1), 200 + 4000 + 700 + REST);
  }
  function sweep(all, pass) {
    const back = pass % 2 === 1;
    (back ? [...all].reverse() : all).forEach((d, i) => setTimeout(() => {
      d.style.transformOrigin = back ? 'right center' : 'left center';
      d.classList.toggle('back', back);
      d.classList.add('turn');
      setTimeout(() => d.classList.remove('turn'), 380);
    }, i * STEP));
    setTimeout(() => sweep(all, pass + 1), all.length * STEP + 900 + REST);
  }
  if (img.complete) lines(); else img.addEventListener('load', lines);
})();
