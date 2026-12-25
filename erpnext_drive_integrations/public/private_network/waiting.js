// Thin clients waiting (P234). The admin approves one only after typing the last characters of its code as the
// person at the PC reads them out; the server checks that match, the admin and the presence rule again on every call.
(function () {
  'use strict';
  const base = '/api/method/erpnext_drive_integrations.private_network.waiting.';
  const status = document.getElementById('pn-status');
  const rows = document.getElementById('tw-rows');
  const say = (text, bad) => { status.textContent = text || ''; status.classList.toggle('pn-bad', !!bad); };
  // The server's YYYY-MM-DD[ rest] as dd-MMM-yy[ rest] (22-Dec-26), our pages' date format (owner, 22 December 2026).
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const shown = (text) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})(.*)$/.exec(String(text || ''));
    return m ? m[3] + '-' + MONTHS[Number(m[2]) - 1] + '-' + m[1].slice(2) + m[4] : text;
  };

  async function call(method, body) {
    const options = {credentials: 'same-origin', headers: {Accept: 'application/json'}};
    if (body) {
      options.method = 'POST';
      options.headers['Content-Type'] = 'application/json';
      options.headers['X-Frappe-CSRF-Token'] = document.querySelector('meta[name=csrf-token]').content;
      options.body = JSON.stringify(body);
    }
    const answer = await fetch(base + method, options);
    let data = {};
    try { data = await answer.json(); } catch (e) { /* not JSON */ }
    if (!answer.ok) {
      let message = 'The request failed.';
      try { message = JSON.parse(JSON.parse(data._server_messages || '[]')[0] || '{}').message || message; } catch (e) { /* keep */ }
      throw new Error(message);
    }
    return data.message || {};
  }

  function cell(row, text, cls) {
    const td = document.createElement('td');
    td.textContent = text;
    if (cls) td.className = cls;
    row.appendChild(td);
    return td;
  }

  // P198: a Windows client's row: its kind beside the name, the PC's own name beside the code (as text).
  const withKind = (td, text) => {
    if (!text) return td;
    const small = document.createElement('div');
    small.className = 'pn-hint';
    small.textContent = text;
    td.appendChild(small);
    return td;
  };

  function line(entry, typed) {
    const tr = document.createElement('tr');
    withKind(withKind(cell(tr, entry.name, 'pn-mono'), entry.kind), entry.key);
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
    const tools = cell(tr, '');
    tools.className = 'pn-tools';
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
        const done = await call('approve', {entry: entry.id, last6: input.value});
        say(`Approved: ${done.name}, on the network until ${done.until ? shown(done.until) : 'its expiry'}.`);
      } catch (error) { say(error.message, true); }
      load();
    });
    const refuse = document.createElement('button');
    refuse.type = 'button';
    refuse.textContent = 'Refuse';
    refuse.addEventListener('click', async () => {
      if (!window.confirm(`Refuse ${entry.name}? Its request is turned down.`)) return;
      try {
        const done = await call('refuse', {entry: entry.id});
        say(entry.kind ? `Refused: ${done.name}.` : `Refused: ${done.name}. If nobody expected it, check for a lost stick.`);
      } catch (error) { say(error.message, true); }
      load();
    });
    tools.append(approve, refuse);
    return tr;
  }

  let busy = false;
  async function load() {
    if (busy || rows.contains(document.activeElement) && document.activeElement.value) return;
    busy = true;
    try {
      const data = await call('waiting_list');
      rows.replaceChildren();
      if (!data.waiting.length) {
        const tr = document.createElement('tr');
        cell(tr, 'No thin client is waiting.', 'pn-hint').colSpan = 7;
        rows.appendChild(tr);
      }
      data.waiting.forEach((entry) => rows.appendChild(line(entry, data.typed)));
    } catch (error) { say(error.message, true); }
    busy = false;
  }

  // Asked by the Desk before signing out: is a code typed here and not sent yet? (session.js asks it)
  window.cloudUnsaved = () => [...rows.querySelectorAll('input')].some((field) => field.value.trim() !== '');
  document.getElementById('tw-refresh').addEventListener('click', load);
  load();
  setInterval(load, 15000);
}());
