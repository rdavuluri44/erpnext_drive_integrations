/* Cameras page (P87). Live view through the recorder's MSE socket and recordings as HLS, both reached only
   through /cameras/stream/ on this site (the ERP checks every request). Play only: nothing here saves a file. */
(() => {
  'use strict';
  const grid = document.getElementById('cam-grid'), detail = document.getElementById('cam-detail');
  const player = document.getElementById('cam-player'), status = document.getElementById('cam-status');
  const title = document.getElementById('cam-detail-title'), mode = document.getElementById('cam-mode');
  const dayInput = document.getElementById('cam-day'), alertsList = document.getElementById('cam-alerts');
  const hoursList = document.getElementById('cam-hours');
  const cards = [...document.querySelectorAll('.cam-card')];
  let current = null, live = null, hls = null, stillTimer = null;

  const say = text => { status.textContent = text || ''; };
  const clock = s => new Date(s * 1000).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'});
  const socketUrl = path => (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + path;

  /* Stills on the overview, refreshed every 15 seconds while the page is visible (little data). */
  function refreshStills() {
    if (document.hidden || !detail.hidden) return;
    for (const card of cards) {
      const img = card.querySelector('.cam-still');
      img.src = card.dataset.still + '&t=' + Date.now();
    }
  }
  stillTimer = setInterval(refreshStills, 15000);
  document.addEventListener('visibilitychange', refreshStills);

  /* ---- Live: go2rtc's MSE protocol (as in Frigate's own player): say which codecs we can play, receive the
     chosen type, then append the fragments as they arrive and stay close to the live edge. ---- */
  const MS = window.ManagedMediaSource || window.MediaSource;
  const CODECS = ['avc1.640029', 'avc1.64002A', 'avc1.640033', 'avc1.42E01E', 'hvc1.1.6.L153.B0', 'mp4a.40.2', 'mp4a.40.5', 'opus'];
  function supportedCodecs() {
    return CODECS.filter(c => MS && MS.isTypeSupported('video/mp4; codecs="' + c + '"')).join(',');
  }

  function stopLive() {
    if (!live) return;
    try { live.ws.close(); } catch (_) {}
    live = null;
  }
  function stopRecording() {
    if (hls) { hls.destroy(); hls = null; }
  }
  function resetPlayer() {
    stopLive(); stopRecording();
    player.pause(); player.removeAttribute('src'); player.srcObject = null; player.load();
  }

  function startLive(card) {
    resetPlayer();
    mode.textContent = 'Live'; say('Connecting…');
    if (!MS) { say('This browser cannot play live video. Use the recordings below.'); return; }
    const ms = new MS(), queue = [];
    let buffer = null;
    if (window.ManagedMediaSource && ms instanceof window.ManagedMediaSource) {
      player.disableRemotePlayback = true; player.srcObject = ms;
    } else {
      player.src = URL.createObjectURL(ms);
    }
    player.controls = false;
    const ws = new WebSocket(socketUrl(card.dataset.live));
    ws.binaryType = 'arraybuffer';
    live = {ws, ms};
    const pump = () => {
      if (!buffer || buffer.updating || !queue.length) return;
      try { buffer.appendBuffer(queue.shift()); } catch (_) { queue.length = 0; }
    };
    ms.addEventListener('sourceopen', () => {
      ws.addEventListener('open', () => ws.send(JSON.stringify({type: 'mse', value: supportedCodecs()})));
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({type: 'mse', value: supportedCodecs()}));
    }, {once: true});
    ws.addEventListener('message', event => {
      if (typeof event.data === 'string') {
        let msg; try { msg = JSON.parse(event.data); } catch (_) { return; }
        if (msg.type === 'mse' && !buffer && ms.readyState === 'open') {
          try { buffer = ms.addSourceBuffer(msg.value); buffer.mode = 'segments'; } catch (_) { say('This camera\'s video cannot be played here.'); return; }
          buffer.addEventListener('updateend', () => {
            const ranges = buffer.buffered;
            if (ranges.length) {
              const end = ranges.end(ranges.length - 1), start = ranges.start(0);
              if (end - player.currentTime > 3) player.currentTime = end - 0.5;
              if (!buffer.updating && end - start > 30) { try { buffer.remove(start, end - 20); return; } catch (_) {} }
            }
            pump();
          });
        } else if (msg.type === 'error') {
          say('The live picture is not available right now.');
        }
        return;
      }
      queue.push(event.data);
      if (queue.length > 60) queue.splice(0, queue.length - 30);
      pump();
      if (player.paused) player.play().then(() => say(''), () => say('Press play to start the live picture.'));
    });
    ws.addEventListener('close', () => { if (live && live.ws === ws) say('The live picture stopped. Press Live to reconnect.'); });
    ws.addEventListener('error', () => say('The live picture could not be opened.'));
  }

  /* ---- Recordings: HLS from the recorder, natively where the browser can (Safari, iPad), else hls.js. ---- */
  function playRecording(url, label) {
    resetPlayer();
    mode.textContent = 'Recording · ' + label; say('Loading…');
    player.controls = true;
    if (player.canPlayType('application/vnd.apple.mpegurl')) {
      player.src = url;
    } else if (window.Hls && window.Hls.isSupported()) {
      hls = new window.Hls({enableWorker: true, lowLatencyMode: false});
      hls.on(window.Hls.Events.ERROR, (_, data) => { if (data.fatal) say('This recording cannot be played.'); });
      hls.loadSource(url); hls.attachMedia(player);
    } else {
      say('This browser cannot play recordings.'); return;
    }
    player.play().then(() => say(''), () => say('Press play to start.'));
  }

  function mark(list, button) {
    for (const b of document.querySelectorAll('.cam-list button[aria-current]')) b.removeAttribute('aria-current');
    if (button) button.setAttribute('aria-current', 'true');
  }

  async function loadDay(card) {
    const [y, m, d] = dayInput.value.split('-').map(Number);
    if (!y) return;
    const start = Math.floor(new Date(y, m - 1, d).getTime() / 1000);
    alertsList.replaceChildren(); hoursList.replaceChildren(); say('Loading the day…');
    const query = new URLSearchParams({camera: card.dataset.camera, start: String(start)});
    let data;
    try {
      const answer = await fetch('/api/method/erpnext_drive_integrations.cameras.api.day?' + query, {credentials: 'same-origin', headers: {Accept: 'application/json'}});
      const body = await answer.json();
      if (!answer.ok) throw new Error(body._server_messages ? JSON.parse(JSON.parse(body._server_messages)[0]).message : 'error');
      data = body.message;
    } catch (error) {
      say(error.message && error.message !== 'error' ? error.message : 'The day could not be loaded.'); return;
    }
    if (current !== card) return;
    const empty = (list, text) => { const li = document.createElement('li'); li.className = 'cam-empty'; li.textContent = text; list.append(li); };
    for (const alert of data.alerts) {
      const li = document.createElement('li'), b = document.createElement('button');
      b.type = 'button';
      const what = document.createElement('span'); what.textContent = alert.labels.length ? alert.labels.join(', ') : 'Alert';
      const when = document.createElement('span'); when.textContent = clock(alert.start);
      b.append(what, when);
      b.addEventListener('click', () => { mark(alertsList, b); playRecording(alert.play, 'alert at ' + clock(alert.start)); });
      li.append(b); alertsList.append(li);
    }
    if (!data.alerts.length) empty(alertsList, 'No alerts on this day.');
    for (const hour of data.hours) {
      const li = document.createElement('li'), b = document.createElement('button');
      b.type = 'button'; b.textContent = clock(hour.start);
      b.title = Math.round(hour.seconds / 60) + ' minutes recorded';
      b.addEventListener('click', () => { mark(hoursList, b); playRecording(hour.play, clock(hour.start)); });
      li.append(b); hoursList.append(li);
    }
    if (!data.hours.length) empty(hoursList, 'No recordings on this day.');
    say('');
  }

  function open(card) {
    current = card;
    grid.hidden = true; detail.hidden = false;
    title.textContent = card.dataset.title;
    const today = new Date();
    dayInput.value = [today.getFullYear(), String(today.getMonth() + 1).padStart(2, '0'), String(today.getDate()).padStart(2, '0')].join('-');
    dayInput.max = dayInput.value;
    startLive(card); loadDay(card);
  }
  function close() {
    resetPlayer(); current = null;
    detail.hidden = true; grid.hidden = false; refreshStills();
  }

  for (const card of cards) card.querySelector('.cam-open').addEventListener('click', () => open(card));
  document.getElementById('cam-back').addEventListener('click', close);
  document.getElementById('cam-live').addEventListener('click', () => { if (current) { mark(null, null); startLive(current); } });
  dayInput.addEventListener('change', () => { if (current) loadDay(current); });
  player.addEventListener('contextmenu', event => event.preventDefault());
  addEventListener('pagehide', resetPlayer);
})();
