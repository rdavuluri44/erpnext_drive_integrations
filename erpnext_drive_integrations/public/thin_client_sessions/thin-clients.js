// The Admin tab "Thin clients" (P369 step 1; the agreed screens of 23 December 2026, table C): the sections Thin clients
// (every thin client and its desks: waiting for approval, online or offline; sortable by each column, filtered by
// status; Approve and Refuse on a waiting one, as "Thin clients waiting", P234) and LocalSend transfers (P311). The
// section Sessions is the session log's own script (sessions.js). Every call is checked again on the server; this
// script only asks and shows, as text, never as markup. Written with AI assistance (Claude Code).
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const status = $('pn-status');
  const say = (text, bad) => { status.textContent = text || ''; status.classList.toggle('pn-bad', !!bad); };
  // A list that did not load (the agreed text; it replaces "The request failed." for lists).
  const LIST_FAILED = 'The list did not load. Nothing was changed. Press Refresh to try again.';
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const two = (n) => String(n).padStart(2, '0');
  // Dates as dd-MMM-yy, HH:MM (22-Dec-26, 14:05), our pages' format (owner, 22 December 2026).
  const when = (value) => {
    const d = typeof value === 'number' ? new Date(value * 1000) : new Date(String(value || '').replace(' ', 'T'));
    return !value || isNaN(d) ? '—' : two(d.getDate()) + '-' + MONTHS[d.getMonth()] + '-' + two(d.getFullYear() % 100) + ', ' + two(d.getHours()) + ':' + two(d.getMinutes());
  };
  const shown = (text) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})(.*)$/.exec(String(text || ''));
    return m ? m[3] + '-' + MONTHS[Number(m[2]) - 1] + '-' + m[1].slice(2) + m[4] : text;
  };

  async function call(path, body) {
    const options = {credentials: 'same-origin', headers: {Accept: 'application/json'}};
    if (body) {
      options.method = 'POST';
      options.headers['Content-Type'] = 'application/json';
      options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;
      options.body = JSON.stringify(body);
    }
    const answer = await fetch('/api/method/erpnext_drive_integrations.' + path, options);
    let data = {};
    try { data = await answer.json(); } catch (e) { /* not JSON */ }
    if (!answer.ok) {
      // The server's own refusal is shown as it is (e.g. "This thin client is no longer waiting. Refresh the list.").
      let message = '';
      try { message = JSON.parse(JSON.parse(data._server_messages || '[]')[0] || '{}').message || ''; } catch (e) { /* keep */ }
      const error = new Error(message || 'The request failed.');
      error.server = !!message;
      throw error;
    }
    return data.message || {};
  }
  const cell = (row, text, cls) => {
    const td = document.createElement('td');
    td.textContent = text;
    if (cls) td.className = cls;
    row.appendChild(td);
    return td;
  };
  // P198: a Windows client's row: its kind beside the name, the PC's own name beside the code (as text).
  const withKind = (td, text) => {
    if (!text) return td;
    const small = document.createElement('div');
    small.className = 'pn-hint';
    small.textContent = text;
    td.appendChild(small);
    return td;
  };
  const empty = (body, text, columns) => {
    const tr = document.createElement('tr');
    cell(tr, text, 'pn-hint').colSpan = columns;
    body.replaceChildren(tr);
  };

  /* ---------- Thin clients ---------- */
  /* TL-MODEL-BEGIN */
  // The status as shown, and the order of the statuses when sorted by them.
  const STATUS = {waiting: 'Waiting for approval', online: 'Online', offline: 'Offline'};
  const RANK = {waiting: 0, online: 1, offline: 2};
  const statusText = (row) => row.status === 'offline' ? 'Offline, last seen ' + when(row.last_seen) : (STATUS[row.status] || '');
  // The rows in the order shown: each PC with its desks right under it (a desk is "<PC>-d<N>"), the PCs sorted by the
  // chosen column, a PC's own row first and its desks by number; only the statuses that are ticked.
  function arrange(rows, key, down, ticked) {
    const value = (r) => key === 'status' ? RANK[r.status] : key === 'asked' || key === 'minutes_left' ? Number(r[key]) || 0 : String(r[key] == null ? '' : r[key]).toLowerCase();
    const compare = (a, b) => { const x = value(a), y = value(b); return (x < y ? -1 : x > y ? 1 : 0) * (down ? -1 : 1); };
    const groups = new Map();
    for (const r of rows) { const g = groups.get(r.pc) || []; g.push(r); groups.set(r.pc, g); }
    const lead = (g) => g.filter((r) => !r.desk).sort(compare)[0] || g.slice().sort(compare)[0];
    const ordered = [...groups.values()].sort((a, b) => compare(lead(a), lead(b)) || String(a[0].pc).localeCompare(String(b[0].pc)));
    const out = [];
    for (const g of ordered) out.push(...g.slice().sort((a, b) => (a.desk - b.desk) || compare(a, b)));
    return out.filter((r) => ticked.includes(r.status));
  }
  /* TL-MODEL-END */
  const section = $('tl-section');
  if (section) {
    const typed = Number(section.dataset.typed) || 6;
    const body = $('tl-rows');
    let rows = [], key = 'name', down = false, busy = false, loaded = false;
    const ticked = () => [...section.querySelectorAll('.tl-filter input:checked')].map((i) => i.value);

    function line(entry) {
      const tr = document.createElement('tr');
      if (entry.desk) tr.className = 'tl-desk';
      withKind(withKind(cell(tr, entry.name, 'pn-mono'), entry.kind), entry.key);
      cell(tr, statusText(entry), entry.status === 'online' ? 'pn-on' : entry.status === 'offline' ? 'pn-off' : '');
      if (entry.status !== 'waiting') { for (let i = 0; i < 6; i++) cell(tr, ''); return tr; }
      withKind(cell(tr, entry.code, 'pn-mono'), entry.device);
      cell(tr, new Date(entry.asked * 1000).toLocaleTimeString());
      cell(tr, entry.address || 'not known', 'pn-mono');
      cell(tr, `${entry.minutes_left} min`);
      const input = document.createElement('input');
      input.autocomplete = 'off';
      input.maxLength = typed + 4;
      input.size = typed + 2;
      input.setAttribute('aria-label', `Last ${typed} characters of the code of ${entry.name}`);
      cell(tr, '').appendChild(input);
      const tools = cell(tr, '', 'pn-tools');
      const approve = document.createElement('button');
      approve.type = 'button';
      approve.className = 'pn-primary';
      approve.textContent = 'Approve';
      approve.addEventListener('click', async () => {
        if (input.value.replace(/\s+/g, '').length !== typed) {
          say(`Type the last ${typed} characters of the code as the person reads them.`, true);
          input.focus();
          return;
        }
        try {
          const done = await call('private_network.waiting.approve', {entry: entry.id, last6: input.value});
          say(`Approved: ${done.name}, on the network until ${done.until ? shown(done.until) : 'its expiry'}.`);
        } catch (error) { say(error.message, true); }
        load(true);
      });
      const refuse = document.createElement('button');
      refuse.type = 'button';
      refuse.textContent = 'Refuse';
      refuse.addEventListener('click', async () => {
        if (!window.confirm(`Refuse ${entry.name}? Its request is turned down.`)) return;
        try {
          const done = await call('private_network.waiting.refuse', {entry: entry.id});
          say(entry.kind ? `Refused: ${done.name}.` : `Refused: ${done.name}. If nobody expected it, check for a lost stick.`);
        } catch (error) { say(error.message, true); }
        load(true);
      });
      tools.append(approve, refuse);
      return tr;
    }
    function paint() {
      for (const th of section.querySelectorAll('th[data-sort]')) {
        if (th.dataset.sort === key) th.setAttribute('aria-sort', down ? 'descending' : 'ascending'); else th.removeAttribute('aria-sort');
      }
      if (!loaded) return;
      if (!rows.length) { empty(body, 'No thin client is waiting.', 8); return; }
      body.replaceChildren(...arrange(rows, key, down, ticked()).map(line));
    }
    async function load(force) {
      // Never while the admin is typing a code (the list is read again every 15 seconds).
      if (busy || (!force && body.contains(document.activeElement) && document.activeElement.value)) return;
      busy = true;
      try {
        const data = await call('private_network.waiting.thin_clients');
        rows = Array.isArray(data.rows) ? data.rows : [];
        loaded = true;
        paint();
        if (data.devices === 'failed') say(LIST_FAILED, true);
      } catch (error) {
        say(error.server ? error.message : LIST_FAILED, true);
      }
      busy = false;
    }
    for (const th of section.querySelectorAll('th[data-sort]')) {
      th.querySelector('button').addEventListener('click', () => {
        if (key === th.dataset.sort) down = !down; else { key = th.dataset.sort; down = false; }
        paint();
      });
    }
    for (const box of section.querySelectorAll('.tl-filter input')) box.addEventListener('change', paint);
    // Asked by the Desk before signing out: is a code typed here and not sent yet? (session.js asks it)
    window.cloudUnsaved = () => [...body.querySelectorAll('input')].some((field) => field.value.trim() !== '');
    $('tl-refresh').addEventListener('click', () => { say(''); load(true); });
    paint();
    load(true);
    setInterval(() => load(false), 15000);
  }

  /* ---------- LocalSend transfers ---------- */
  const transfers = $('ls-section');
  if (transfers) {
    const body = $('ls-rows');
    async function load() {
      try {
        const data = await call('thinclient_sessions.localsend_api.transfers');
        const list = Array.isArray(data.transfers) ? data.transfers : [];
        if (!list.length) { empty(body, 'No files sent yet.', 5); return; }
        body.replaceChildren(...list.map((t) => {
          const tr = document.createElement('tr');
          cell(tr, when(t.at)); cell(tr, t.from); cell(tr, t.to); cell(tr, t.file); cell(tr, t.result);
          return tr;
        }));
      } catch (error) { say(error.server ? error.message : LIST_FAILED, true); }
    }
    $('ls-refresh').addEventListener('click', () => { say(''); load(); });
    load();
  }
}());
