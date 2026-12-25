// The thin clients' web sites list (P374). The texts are the ones the owner agreed (24 December 2026). Every change is
// checked on the server; this script only shows and collects. Written as text, never as markup. Written with AI
// assistance (Claude).
(function () {
  'use strict';
  const base = '/api/method/erpnext_drive_integrations.thinclient_sessions.web_sites_api.';
  const $ = (id) => document.getElementById(id);
  const say = (text, bad) => { $('ws-status').textContent = text || ''; $('ws-status').classList.toggle('pn-bad', !!bad); };
  const NOT_SAVED = 'Not saved. Nothing was changed. Try again.';
  let sites = [], stored = '[]';

  async function call(method, body) {
    const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || '';
    const answer = await fetch(base + method, body === undefined
      ? {credentials: 'same-origin', headers: {Accept: 'application/json'}}
      : {method: 'POST', credentials: 'same-origin', body: JSON.stringify(body),
         headers: {Accept: 'application/json', 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': csrf}});
    let data = {};
    try { data = await answer.json(); } catch (e) { /* not JSON */ }
    if (!answer.ok) throw new Error(NOT_SAVED);
    return data.message || {};
  }
  // "today 10:42", or the date as dd-MMM-yy and the time (the site's date format on our own pages).
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const when = (unix) => {
    const d = new Date(unix * 1000), now = new Date();
    const time = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    if (d.toDateString() === now.toDateString()) return 'today ' + time;
    return String(d.getDate()).padStart(2, '0') + '-' + MONTHS[d.getMonth()] + '-' + String(d.getFullYear() % 100).padStart(2, '0') + ' ' + time;
  };
  const button = (text, fn) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = text; b.addEventListener('click', fn); return b; };
  const cell = (tr, content, cls) => { const td = document.createElement('td'); if (cls) td.className = cls;
    (Array.isArray(content) ? content : [content]).forEach((c) => td.append(c)); tr.append(td); return td; };

  function draw() {
    const body = $('ws-sites');
    body.replaceChildren();
    for (const site of sites) {
      const tr = document.createElement('tr'); tr.className = 'ws-site';
      cell(tr, site.name + ' · ' + site.host);
      const tick = document.createElement('input'); tick.type = 'checkbox'; tick.checked = !!site.media;
      tick.addEventListener('change', () => { site.media = tick.checked; });
      const label = document.createElement('label'); label.append(tick, ' Camera and microphone');
      cell(tr, label);
      cell(tr, button('Remove', () => { sites = sites.filter((s) => s !== site); draw(); }));
      body.append(tr);
      for (const host of site.addresses) {
        const sub = document.createElement('tr');
        cell(sub, '↳ ' + host, 'ws-sub'); cell(sub, '');
        cell(sub, button('Remove', () => { site.addresses = site.addresses.filter((h) => h !== host); draw(); }));
        body.append(sub);
      }
      for (const b of site.blocked || []) {
        const sub = document.createElement('tr');
        cell(sub, '↳ ' + b.host + ' · blocked · needed by ' + site.name + ' · ' + b.times + (b.times === 1 ? ' time' : ' times') + ', last ' + when(b.last), 'ws-sub ws-blocked');
        cell(sub, '');
        cell(sub, [button('Add', () => { site.addresses.push(b.host); site.blocked = site.blocked.filter((x) => x !== b); draw(); }),
                   ' ', button('Ignore', () => ignore(site, b))]);
        body.append(sub);
      }
      const add = document.createElement('tr');
      const input = document.createElement('input'); input.maxLength = 300;
      const wrap = document.createElement('div'); wrap.className = 'ws-add';
      wrap.append(input, button('Add an address it needs', () => {
        const text = input.value.trim(); if (!text) return;
        site.addresses.push(text); draw();
      }));
      cell(add, wrap, 'ws-sub'); cell(add, ''); cell(add, '');
      body.append(add);
    }
  }

  async function ignore(site, b) {
    try {
      const page = await call('ignore', {site: site.id, host: b.host});
      site.blocked = site.blocked.filter((x) => x !== b);
      const fresh = (page.sites || []).find((s) => s.id === site.id);
      if (fresh) site.blocked = fresh.blocked;
      draw();
    } catch (e) { say(NOT_SAVED, true); }
  }

  const listed = () => sites.map((s) => ({id: s.id, name: s.name, address: s.address, media: !!s.media, addresses: s.addresses}));
  // Asked by the Desk before signing out: is something here not saved yet? (session.js asks it)
  window.cloudUnsaved = () => JSON.stringify(listed()) !== stored
    || [...document.querySelectorAll('#ws-sites .ws-add input, #ws-new-name, #ws-new-address')].some((field) => field.value.trim() !== '');

  async function load() {
    try {
      const page = await call('get');
      sites = page.sites || [];
      stored = JSON.stringify(listed());
      draw();
    } catch (e) { say(NOT_SAVED, true); }
  }

  async function save() {
    say('');
    const list = listed();
    try {
      const answer = await call('save', {sites: list});
      if (!answer.ok) { say(answer.message || NOT_SAVED, true); return; }
      sites = answer.sites || [];
      stored = JSON.stringify(listed());
      draw();
      say(answer.message);
    } catch (e) { say(NOT_SAVED, true); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('ws-save').addEventListener('click', save);
    $('ws-add-site').addEventListener('click', () => {
      const name = $('ws-new-name').value.trim(), address = $('ws-new-address').value.trim();
      if (!name || !address) return;
      let host = address;
      try { host = new URL(address.includes('://') ? address : 'https://' + address).hostname; } catch (e) { /* the server says */ }
      sites.push({id: '', name, address, host, media: false, addresses: [], blocked: []});
      $('ws-new-name').value = ''; $('ws-new-address').value = '';
      draw();
    });
    load();
  });
})();
