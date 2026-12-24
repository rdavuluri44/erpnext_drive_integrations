// The thin clients' session log (P236). Every read is checked on the server; this script only shows. Written as text,
// never as markup. Written with AI assistance (Claude).
(function () {
  'use strict';
  const base = '/api/method/erpnext_drive_integrations.thinclient_sessions.api.';
  const $ = (id) => document.getElementById(id);
  const say = (text, bad) => { $('tc-status').textContent = text || ''; $('tc-status').classList.toggle('pn-bad', !!bad); };
  const REASONS = {'sign-out': 'sign-out', idle: 'idle', restart: 'restart', 'short-session': 'short session ended',
    'restricted-hours': 'restricted hours', unknown: 'unknown'};

  // A list that did not load (P369 step 1, the agreed screens, table C; replaces "The request failed."). A network that
  // does not answer at all says the same.
  const LIST_FAILED = 'The list did not load. Nothing was changed. Press Refresh to try again.';
  async function call(method, params) {
    let answer;
    try {
      answer = await fetch(base + method + (params ? '?' + new URLSearchParams(params) : ''),
                           {credentials: 'same-origin', headers: {Accept: 'application/json'}});
    } catch (e) { throw new Error(LIST_FAILED); }
    let data = {};
    try { data = await answer.json(); } catch (e) { /* not JSON */ }
    if (!answer.ok) throw new Error(answer.status === 403 ? 'You may not read the session log.' : LIST_FAILED);
    return data.message || {};
  }
  // Dates as dd-MMM-yy (22-Dec-26), the site's date format on our own pages (owner, 22 December 2026).
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const when = (unix) => {
    if (!unix) return '—';
    const d = new Date(unix * 1000);
    return String(d.getDate()).padStart(2, '0') + '-' + MONTHS[d.getMonth()] + '-' + String(d.getFullYear() % 100).padStart(2, '0') + ', ' + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  };
  const span = (seconds) => {
    seconds = Math.max(0, seconds | 0);
    const h = Math.floor(seconds / 3600), m = Math.floor((seconds % 3600) / 60);
    return h ? `${h} h ${m} min` : `${m} min`;
  };
  function fill(id, rows, columns, empty) {
    const body = $(id);
    body.replaceChildren();
    if (!rows.length) {
      const tr = document.createElement('tr'), td = document.createElement('td');
      td.colSpan = columns; td.className = 'pn-hint'; td.textContent = empty; tr.append(td); body.append(tr);
      return;
    }
    for (const cells of rows) {
      const tr = document.createElement('tr');
      for (const text of cells) { const td = document.createElement('td'); td.textContent = text; tr.append(td); }
      body.append(tr);
    }
  }
  async function live() {
    const data = await call('live');
    fill('tc-live', (data.sessions || []).map((s) => [`${s.full_name} (${s.user})`, s.device, s.site || '—',
      when(s.started)]), 4, 'Nobody is on Personal now.');
  }
  async function totals() {
    const data = await call('totals', {period: $('tc-period').value});
    fill('tc-totals', (data.people || []).map((p) => [`${p.full_name} (${p.user})`, span(p.Work), span(p.Personal)]), 3,
         'No time recorded in this period.');
  }
  async function sessions() {
    const data = await call('sessions', {limit: 200});
    fill('tc-sessions', (data.sessions || []).map((s) => [`${s.full_name} (${s.user})`, s.short ? `${s.profile} (short)` : s.profile, s.device,
      s.site || '—', when(s.started), s.status === 'open' ? 'open' : when(s.ended),
      s.status === 'open' ? '—' : span(s.duration), REASONS[s.reason] || '—']), 8, 'No sessions yet.');
  }
  async function load() {
    try { await Promise.all([live(), totals(), sessions()]); say(''); } catch (error) { say(error.message, true); }
  }
  $('tc-refresh').addEventListener('click', load);
  $('tc-period').addEventListener('change', () => totals().catch((e) => say(e.message, true)));
  load();
  setInterval(() => live().catch(() => {}), 30000);
}());
