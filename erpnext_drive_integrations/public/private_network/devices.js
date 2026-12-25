// The Devices page (P196). Every action is checked again on the server; this script only asks and shows.
(function () {
  'use strict';
  const base = '/api/method/erpnext_drive_integrations.private_network.api.';
  const status = document.getElementById('pn-status');
  const say = (text, bad) => { status.textContent = text || ''; status.classList.toggle('pn-bad', !!bad); };
  // The list that did not load (P369 step 1, the agreed screens, table C; it replaces "The request failed." there). The
  // server's own refusal is still shown as it is; the actions keep their texts.
  const LIST_FAILED = 'The list did not load. Nothing was changed. Press Refresh to try again.';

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
      let message = '';
      try { message = JSON.parse(JSON.parse(data._server_messages || '[]')[0] || '{}').message || ''; } catch (e) { /* keep */ }
      const error = new Error(message || 'The request failed.');
      error.server = !!message;
      throw error;
    }
    return data.message || {};
  }

  // Dates as dd-MMM-yy (22-Dec-26), the site's date format on our own pages (owner, 22 December 2026).
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  // The server's YYYY-MM-DD[ rest] as dd-MMM-yy[ rest].
  const shown = (text) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})(.*)$/.exec(String(text || ''));
    return m ? m[3] + '-' + MONTHS[Number(m[2]) - 1] + '-' + m[1].slice(2) + m[4] : text;
  };
  const when = (value) => {
    if (!value || value.startsWith('0001-')) return '—';
    const d = new Date(value);
    return isNaN(d) ? '—' : String(d.getDate()).padStart(2, '0') + '-' + MONTHS[d.getMonth()] + '-' + String(d.getFullYear() % 100).padStart(2, '0') + ', ' + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
  };

  function cell(row, text, cls) {
    const td = document.createElement('td');
    td.textContent = text;
    if (cls) td.className = cls;
    row.appendChild(td);
    return td;
  }

  function act(device, method, label) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.addEventListener('click', async () => {
      const typed = window.prompt(`${label} "${device.name}"? Type the device name to confirm.`);
      if (typed === null) return;
      try {
        await call(method, {node_id: device.id, confirm: typed});
        say(`${label}: ${device.name} — done.`);
        load();
      } catch (error) { say(error.message, true); }
    });
    return button;
  }

  async function load() {
    const body = document.getElementById('pn-devices');
    try {
      const data = await call('devices');
      body.textContent = '';
      if (!data.devices.length) {
        const row = document.createElement('tr');
        cell(row, 'No devices yet.', 'pn-hint').colSpan = 8;
        body.appendChild(row);
      }
      for (const device of data.devices) {
        const row = document.createElement('tr');
        const name = cell(row, device.name);
        if (device.weak_fingerprint) {
          const flag = document.createElement('span');
          flag.className = 'pn-flag';
          flag.textContent = 'weak PC IDs';
          flag.title = 'This PC has fewer than two strong hardware IDs; its stick is bound less firmly (see the SOP).';
          name.appendChild(flag);
        }
        cell(row, device.tags.join(', ') || '—');
        cell(row, device.user || '—');
        cell(row, device.addresses.join(' ') || '—', 'pn-mono');
        cell(row, device.online ? 'yes' : 'no', device.online ? 'pn-on' : 'pn-off');
        cell(row, when(device.last_seen));
        cell(row, when(device.expiry));
        const tools = cell(row, '', 'pn-tools');
        tools.appendChild(act(device, 'expire', 'Expire now'));
        tools.appendChild(act(device, 'remove', 'Remove'));
        body.appendChild(row);
      }
    } catch (error) { say(error.server ? error.message : LIST_FAILED, true); }
  }

  document.getElementById('pn-approve').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    try {
      const done = await call('approve', {code: form.code.value, confirm: form.confirm.value});
      say(`Approved: ${done.name || done.id}, on the network until ${shown(done.until)}. Remove its old device below if it is still listed.`);
      form.reset();
      load();
    } catch (error) { say(error.message, true); }
  });

  document.getElementById('pn-key').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    const out = document.getElementById('pn-key-out');
    try {
      const made = await call('one_time_key', {tag: form.tag.value, hours: form.hours.value, confirm: form.confirm.value});
      out.textContent = `Key for one ${form.tag.value} device, valid until ${shown(made.until)}: ${made.key}`;
      out.hidden = false;
      form.confirm.value = '';
      say('Copy the key now; it is not shown again.');
    } catch (error) { out.hidden = true; say(error.message, true); }
  });

  // Asked by the Desk before signing out: is something here not saved yet? (session.js asks it)
  window.cloudUnsaved = () => [...document.querySelectorAll('#pn-approve input[name=code], #pn-approve input[name=confirm], #pn-key input[name=confirm]')]
    .some((field) => field.value.trim() !== '');
  document.getElementById('pn-refresh').addEventListener('click', load);
  load();
})();
