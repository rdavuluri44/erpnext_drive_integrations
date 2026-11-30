// Face attendance trial (P95; owner and MD, 29 November 2026). Enrol a face and try attendance by face with the
// phone's camera. The attendance check records nothing: it shows whom the server recognises, with the scores.
(() => {
'use strict';
const root = document.getElementById('face-app');
const AGREEMENT = '2026-11-draft-2'; // docs/sop/face-attendance-agreement.md
const SIDES = ['Front', 'Turned left', 'Turned right', 'Looking up', 'Looking down'];
const S = {sites: [], site: null, view: 'enrol', people: [], worker: '', shots: [], stream: null, facing: 'environment',
           busy: false, info: null, result: null, language: 'English', accepted: false, identity: false};
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const $ = s => root.querySelector(s);

function toast(message, error = false) {
  document.querySelector('.toast')?.remove();
  const d = document.createElement('div');
  d.className = 'toast' + (error ? ' error' : '');
  d.setAttribute('role', 'status');
  d.textContent = message;
  document.body.append(d);
  setTimeout(() => d.remove(), 7000);
}

async function api(method, args = {}, post = false) {
  if (!navigator.onLine) throw Error('You are offline. Nothing was sent. Reconnect and try again.');
  let url = '/api/method/erpnext_drive_integrations.custom_hr.api.' + method;
  const options = {credentials: 'same-origin', cache: 'no-store', headers: {Accept: 'application/json'}};
  if (post) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;
    options.body = JSON.stringify(args);
  } else {
    url += '?' + new URLSearchParams(args);
  }
  let response;
  try { response = await fetch(url, options); } catch (_) { throw Error('Connection lost. Nothing is confirmed. Try again.'); }
  let body;
  try { body = await response.json(); } catch (_) { throw Error('Please sign in again through ERPNext.'); }
  if (!response.ok || body.exc) {
    let message = body.message || 'Could not complete this action.';
    if (body._server_messages) { try { message = JSON.parse(JSON.parse(body._server_messages)[0]).message; } catch (_) {} }
    throw Error(new DOMParser().parseFromString(String(message), 'text/html').body.textContent || 'Could not complete this action.');
  }
  return body.message;
}

async function busy(fn) {
  if (S.busy) return;
  S.busy = true;
  root.querySelectorAll('button').forEach(b => { b.disabled = true; });
  try { await fn(); } catch (e) { toast(e.message, true); } finally { S.busy = false; render(); }
}

let cameraTurn = 0; // each start gets a number; a stream that arrives after a newer start is stopped at once

function stopCamera() {
  cameraTurn++;
  S.stream?.getTracks().forEach(t => t.stop());
  S.stream = null;
}

async function startCamera() {
  stopCamera();
  const turn = cameraTurn;
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({video: {facingMode: {ideal: S.facing}, width: {ideal: 1280}, height: {ideal: 1280}}, audio: false});
  } catch (_) {
    throw Error('The camera could not start. Allow the camera for this site in the browser and try again.');
  }
  if (turn !== cameraTurn) { stream.getTracks().forEach(t => t.stop()); return; }
  S.stream = stream;
  const video = $('#camera');
  if (video) { video.srcObject = stream; await video.play().catch(() => {}); }
}

function photo() {
  const v = $('#camera');
  if (!v || !v.videoWidth) throw Error('The camera is not ready yet.');
  const scale = Math.min(1, 1280 / Math.max(v.videoWidth, v.videoHeight));
  const c = document.createElement('canvas');
  c.width = Math.round(v.videoWidth * scale);
  c.height = Math.round(v.videoHeight * scale);
  c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
  return c.toDataURL('image/jpeg', 0.85);
}

function cameraBlock(takeLabel) {
  return `<video id="camera" autoplay playsinline muted aria-label="Camera"></video>
    <div class="row"><button id="take" class="primary">${esc(takeLabel)}</button>
    <button id="flip">${S.facing === 'environment' ? 'Use the front camera' : 'Use the back camera'}</button></div>`;
}

function enrolView() {
  const enrolable = S.people.filter(p => p.may_enrol);
  const options = enrolable.map(p => `<option value="${esc(p.employee)}"${p.employee === S.worker ? ' selected' : ''}>${esc(p.employee_name)} · ${esc(p.face)}</option>`).join('');
  const next = SIDES[S.shots.length];
  return `<div class="card"><h2>1. The worker</h2>
    ${enrolable.length ? `<select id="worker" aria-label="Worker"><option value="">Choose the worker</option>${options}</select>` : '<p class="muted">Nobody deployed on this project may be enrolled by you.</p>'}
    </div>
    <div class="card"><h2>2. Agreement and identity</h2>
    <p class="muted">Agreement ${esc(AGREEMENT)}. The worker reads it, or has it read to them, in the language they choose.</p>
    <input id="language" type="text" value="${esc(S.language)}" aria-label="Language the agreement was shown in">
    <label class="check"><input id="accepted" type="checkbox"${S.accepted ? ' checked' : ''}> The worker read the face attendance agreement and accepts it.</label>
    <label class="check"><input id="identity" type="checkbox"${S.identity ? ' checked' : ''}> I checked the worker's identity document.</label>
    </div>
    <div class="card"><h2>3. Five photographs</h2>
    <div class="shots">${SIDES.map((s, i) => `<span class="${i < S.shots.length ? 'done' : ''}">${i < S.shots.length ? '✓ ' : ''}${esc(s)}</span>`).join('')}</div>
    ${next ? `<p>Next: <strong>${esc(next)}</strong>. One face only, in good light, close enough to fill the middle.</p>${cameraBlock('Take: ' + next)}`
           : '<p class="result good">All five photographs are taken.</p>'}
    <div class="row">${S.shots.length ? '<button id="restart">Start the photographs again</button>' : ''}
    <button id="enrol" class="primary"${S.shots.length === SIDES.length ? '' : ' disabled'}>Enrol this face</button></div>
    </div>`;
}

function checkView() {
  return `<div class="card"><h2>Attendance by face</h2>
    <p class="muted">The photograph is compared with everyone deployed on this project. Nothing is recorded: this only shows whom the server recognises.</p>
    ${cameraBlock('Check this face')}</div>${S.result ? resultView(S.result) : ''}`;
}

function resultView(r) {
  const title = r.decision === 'match' ? `Recognised: ${r.candidates[0]?.employee_name || r.employee}`
    : r.decision === 'uncertain' ? 'Not sure: a person decides' : 'Not recognised';
  const rows = (r.candidates || []).map(c => `<tr><td>${esc(c.employee_name)}</td><td>${esc(c.score)}</td></tr>`).join('');
  const crowd = r.crowd ? `<p>${r.crowd.wins ? '<strong>Wrong person:</strong> a' : 'Closest of the'} ${esc(r.crowd.size)} synthetic strangers scored ${esc(r.crowd.closest)} (stranger #${esc(r.crowd.index)}).</p>` : '';
  return `<div class="card"><p class="result ${r.decision === 'match' ? 'good' : 'bad'}">${esc(title)}</p>
    ${r.note ? `<p>${esc(r.note)}</p>` : ''}
    ${rows ? `<table><tr><td><strong>Looks like</strong></td><td><strong>Score</strong></td></tr>${rows}</table>` : ''}
    <p class="muted">Match from ${esc(S.info?.match)}${r.live !== undefined ? ` · live face ${esc(r.live)}` : ''} · ${esc(r.deployed)} deployed, ${esc(r.not_enrolled)} not enrolled, ${esc(r.needs_re_enrolment)} to enrol again</p>
    ${crowd}</div>`;
}

function render() {
  const site = S.sites.find(s => s.name === S.site);
  root.innerHTML = `<h1>Face trial</h1>
    <p class="muted">Test only. The photographs are not kept: the server keeps encrypted face numbers of enrolled workers.${S.info?.test_crowd ? ' Every check also meets the test crowd: ' + esc(S.info.test_crowd) + '.' : ''}</p>
    <select id="site" aria-label="Site">${S.sites.map(s => `<option value="${esc(s.name)}"${s.name === S.site ? ' selected' : ''}>${esc(s.site_name || s.name)}${s.project ? ' · ' + esc(s.project) : ''}</option>`).join('')}</select>
    <div class="tabs" role="tablist"><button id="tab-enrol" class="${S.view === 'enrol' ? 'active' : ''}" role="tab" aria-selected="${S.view === 'enrol'}">Enrol a face</button>
    <button id="tab-check" class="${S.view === 'check' ? 'active' : ''}" role="tab" aria-selected="${S.view === 'check'}">Attendance by face</button></div>
    ${site ? (S.view === 'enrol' ? enrolView() : checkView()) : '<p>No site is open to you for face attendance.</p>'}`;
  wire();
  if ($('#camera')) startCamera().catch(e => toast(e.message, true));
  else stopCamera();
}

function wire() {
  $('#site')?.addEventListener('change', e => busy(async () => { S.site = e.target.value; S.result = null; S.shots = []; await loadPeople(); }));
  $('#tab-enrol')?.addEventListener('click', () => { S.view = 'enrol'; S.result = null; render(); });
  $('#tab-check')?.addEventListener('click', () => { S.view = 'check'; render(); });
  $('#worker')?.addEventListener('change', e => { S.worker = e.target.value; S.accepted = S.identity = false; render(); });
  $('#language')?.addEventListener('input', e => { S.language = e.target.value; });
  $('#accepted')?.addEventListener('change', e => { S.accepted = e.target.checked; });
  $('#identity')?.addEventListener('change', e => { S.identity = e.target.checked; });
  $('#flip')?.addEventListener('click', () => { S.facing = S.facing === 'environment' ? 'user' : 'environment'; render(); });
  $('#restart')?.addEventListener('click', () => { S.shots = []; render(); });
  $('#take')?.addEventListener('click', () => busy(async () => {
    const shot = photo();
    if (S.view === 'enrol') { S.shots.push(shot); return; }
    S.result = await api('face_identify', {site: S.site, photo: shot}, true);
  }));
  $('#enrol')?.addEventListener('click', () => busy(async () => {
    const language = S.language.trim();
    if (!S.worker) throw Error('Choose the worker first.');
    if (!S.accepted || !S.identity) throw Error('Record the agreement and the identity check first.');
    if (!language) throw Error('Name the language the agreement was shown in.');
    const done = await api('face_enrol', {employee: S.worker, photos: S.shots,
      consent: {accepted: true, identity_checked: true, agreement_version: AGREEMENT, language}}, true);
    S.shots = [];
    S.accepted = S.identity = false;
    toast(`Enrolled from ${done.angles} photographs.`);
    await loadPeople();
  }));
}

async function loadPeople() {
  S.people = S.site ? (await api('face_people', {site: S.site})).workers : [];
  if (!S.people.some(p => p.employee === S.worker && p.may_enrol)) S.worker = '';
}

window.addEventListener('pagehide', stopCamera);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stopCamera();
  else if ($('#camera') && !S.stream) startCamera().catch(e => toast(e.message, true));
});
(async () => {
  try {
    S.info = await api('face_sites');
    S.sites = S.info.sites || [];
    S.site = S.sites[0]?.name || null;
    await loadPeople();
  } catch (e) {
    root.innerHTML = `<h1>Face trial</h1><p>${esc(e.message)}</p>`;
    return;
  }
  render();
})();
})();
