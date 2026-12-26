// The list of outside websites and what people asked for (P374, P397). The texts are the ones the owner agreed (24 and 26
// December 2026). Every change is checked on the server; this script only shows and collects. Written as text, never as
// markup. Written with AI assistance (Claude).
(function () {
  'use strict';
  const base = '/api/method/erpnext_drive_integrations.thinclient_sessions.web_sites_api.';
  const $ = (id) => document.getElementById(id);
  const say = (text, bad) => { $('ws-status').textContent = text || ''; $('ws-status').classList.toggle('pn-bad', !!bad); };
  const NOT_SAVED = 'Not saved. Nothing was changed. Try again.';
  const NEVER = 'This site cannot be approved. It is for private mail, file sharing or social media.';
  const BROKEN = {not_work: 'This does not follow the guidelines: it is not for our work.',
                  personal_send_out: 'This does not follow the guidelines: people can send files out with a personal account.'};
  const WHY = 'Write why it is still needed. The other administrators will see it.';
  const QUESTIONS = [['work', 'Is it for our work?'], ['personal', 'Can people sign in with a personal account?'],
                     ['send_out', 'Can files be sent out through it?']];
  const TICKS = [['media', 'Camera and microphone'], ['upload', 'Upload files'], ['download', 'Download files']];
  let sites = [], stored = '[]', version = '', asked = 0;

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
  const make = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
  const button = (text, fn) => { const b = make('button', text); b.type = 'button'; b.addEventListener('click', fn); return b; };
  const cell = (tr, content, cls) => { const td = document.createElement('td'); if (cls) td.className = cls;
    (Array.isArray(content) ? content : [content]).forEach((c) => td.append(c)); tr.append(td); return td; };
  const choice = (type, name, text, on, fn) => {
    const box = document.createElement('input'), label = document.createElement('label');
    box.type = type; if (name) box.name = name; box.checked = on;
    box.addEventListener('change', () => fn(box.checked));
    label.append(box, ' ' + text);
    return label;
  };
  const ticks = (site) => TICKS.map(([key, text]) => choice('checkbox', '', text, !!site[key], (on) => { site[key] = on; }));
  // The three questions of one site; `it` keeps the answers (work, personal, send_out).
  const questions = (it) => QUESTIONS.map(([key, text]) => {
    const row = make('div', '', 'ws-ask'), name = 'ws-q' + (++asked);
    row.setAttribute('role', 'radiogroup'); row.setAttribute('aria-label', text);
    row.append(make('p', text), choice('radio', name, 'Yes', it[key] === true, () => { it[key] = true; }),
               choice('radio', name, 'No', it[key] === false, () => { it[key] = false; }));
    return row;
  });
  // true when all three are answered; else the first open one gets the focus.
  const answered = (it, within) => {
    const open = QUESTIONS.findIndex(([key]) => typeof it[key] !== 'boolean');
    if (open < 0) return true;
    const row = within.querySelectorAll('.ws-ask')[open];
    if (row) row.querySelector('input').focus();
    return false;
  };

  // One question or notice in front of the page. With a box: what was written, or null after "Go back" or Escape.
  function tell(text, yes, box) {
    return new Promise((resolve) => {
      const dialog = document.createElement('dialog'), area = document.createElement('textarea');
      dialog.id = 'ws-say';
      const done = (value) => { if (!dialog.isConnected) return; dialog.remove(); resolve(value); };
      const p = make('p', text, 'ws-stop'); p.id = 'ws-say-text'; dialog.setAttribute('aria-labelledby', p.id);
      const row = make('div', '', 'ws-add');
      row.append(button(yes, () => {
        if (!box) return done('');
        if (!area.value.trim()) return area.focus();
        done(area.value.trim());
      }));
      if (box) { row.append(button('Go back', () => done(null))); area.maxLength = 300; area.setAttribute('aria-labelledby', p.id); }
      dialog.addEventListener('close', () => done(null));
      dialog.append(p, ...(box ? [area] : []), row);
      document.body.append(dialog);
      dialog.showModal();
      if (box) area.focus();
    });
  }
  const askWhy = (broken) => tell(broken.map((code) => BROKEN[code]).filter(Boolean).concat(WHY).join(' '), 'Approve anyway', true);

  // ---------- what people asked for ----------

  // A card stays as it is while its request waits, so half-filled answers outlive a decision on another one.
  const cards = new Map();

  function drawRequests(list) {
    const card = $('ws-requests');
    if (!card) return;
    card.hidden = !list.length;
    for (const id of [...cards.keys()]) if (!list.some((r) => r.id === id)) cards.delete(id);
    for (const r of list) {
      if (cards.has(r.id)) continue;
      const box = make('div', '', 'ws-request'), it = {name: r.host.slice(0, 40)};
      const name = document.createElement('input'); name.maxLength = 40; name.value = it.name;
      const label = make('label', 'Name '); label.append(name);
      const form = make('div', '', 'pn-form'); form.append(label);
      const tickRow = make('div', '', 'ws-ask'); tickRow.append(...ticks(it));
      const buttons = make('div', '', 'ws-add');
      buttons.append(button('Approve', async () => {
        if (!answered(it, box)) return;
        await decide({...it, name: name.value.trim(), id: r.id, approve: true});
      }), button('Refuse', async () => {
        const why = await tell('Why do you refuse? ' + r.person + ' will see this.', 'Refuse', true);
        if (why !== null) await decide({id: r.id, approve: false, why});
      }));
      box.append(make('p', r.person + ' asks for ' + r.host + '. Reason: ' + r.reason), ...questions(it), tickRow, form, buttons);
      cards.set(r.id, box);
    }
    card.replaceChildren(...list.map((r) => cards.get(r.id)));
  }

  async function loadRequests() { drawRequests((await call('requests')).requests || []); }

  async function decide(body) {
    say('');
    try {
      const answer = await call('decide', body);
      if (answer.error === 'needs_why') {
        const why = await askWhy(answer.broken || []);
        return why === null ? undefined : decide({...body, why});
      }
      if (answer.error === 'never') { await tell(NEVER, 'OK'); return; }
      if (!answer.ok) say(answer.message || NOT_SAVED, true);
      if (answer.ok || answer.error === 'decided' || answer.error === 'not_found') await loadRequests();
      if (answer.ok && body.approve) await takeIn();
    } catch (e) { say(NOT_SAVED, true); }
  }

  // The approved site comes on the list. What waits here for Save stays, unless somebody else changed the list too: then
  // Save says that it was made from an older one.
  async function takeIn() {
    if (!window.cloudUnsaved()) return loadSites();
    const page = await call('get'), had = JSON.parse(stored), ids = new Set(had.map((s) => s.id));
    const [old, added] = [true, false].map((known) => (page.sites || []).filter((s) => ids.has(s.id) === known));
    if (JSON.stringify(listed(old)) !== stored) return;
    sites.push(...added);
    version = page.version;
    stored = JSON.stringify(listed(page.sites));
    draw();
  }

  // ---------- the list ----------

  function draw() {
    const body = $('ws-sites');
    body.replaceChildren();
    for (const site of sites) {
      const tr = document.createElement('tr'); tr.className = 'ws-site';
      cell(tr, site.name + ' · ' + site.host);
      cell(tr, ticks(site));
      cell(tr, button('Remove', () => { sites = sites.filter((s) => s !== site); draw(); }));
      body.append(tr);
      if (site.ask) {
        const sub = document.createElement('tr');
        cell(sub, questions(site), 'ws-sub ws-questions'); cell(sub, ''); cell(sub, '');
        body.append(sub);
      }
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

  const listed = (list = sites) => list.map((s) => ({id: s.id, name: s.name, address: s.address, media: !!s.media, upload: !!s.upload, download: !!s.download,
    addresses: s.addresses, work: s.work, personal: s.personal, send_out: s.send_out}));
  // Asked by the Desk before signing out: is something here not saved yet? (session.js asks it)
  window.cloudUnsaved = () => JSON.stringify(listed()) !== stored
    || [...document.querySelectorAll('#ws-sites .ws-add input, #ws-new-name, #ws-new-address, #ws-say textarea')].some((field) => field.value.trim() !== '');

  function show(page) {
    sites = page.sites || [];
    version = page.version || '';
    stored = JSON.stringify(listed());
    draw();
  }
  // A message here: the list in force has an address that cannot be taken over; it says which.
  async function loadSites() { const page = await call('get'); show(page); if (page.message) say(page.message, true); }

  async function load() {
    try { await loadSites(); await loadRequests(); } catch (e) { say(NOT_SAVED, true); }
  }

  // whys: the reasons written for this save, by site.
  async function save(whys = new Map()) {
    say('');
    for (const site of sites) if (site.ask && !answered(site, $('ws-sites').querySelectorAll('.ws-questions')[sites.filter((s) => s.ask).indexOf(site)])) return;
    try {
      const answer = await call('save', {version, sites: listed().map((s, i) => ({...s, why: whys.get(sites[i])}))});
      const site = sites[answer.index];
      if (answer.error === 'needs_answers' && site) {
        site.ask = true; draw();
        answered(site, $('ws-sites').querySelectorAll('.ws-questions')[sites.filter((s) => s.ask).indexOf(site)]);
        return;
      }
      if (answer.error === 'needs_why' && site) {
        const why = await askWhy(answer.broken || []);
        if (why === null) return;
        return save(whys.set(site, why));
      }
      if (answer.error === 'never') { await tell(NEVER, 'OK'); return; }
      if (!answer.ok) {
        // Somebody else changed the list meanwhile: show it as it is now.
        if (answer.error === 'changed') await load();
        say(answer.message || NOT_SAVED, true);
        return;
      }
      show(answer);
      say(answer.message);
      await loadRequests();
    } catch (e) { say(NOT_SAVED, true); }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('ws-save').addEventListener('click', () => save());
    $('ws-add-site').addEventListener('click', () => {
      const name = $('ws-new-name').value.trim(), address = $('ws-new-address').value.trim();
      if (!name || !address) return;
      let host = address;
      try { host = new URL(address.includes('://') ? address : 'https://' + address).hostname; } catch (e) { /* the server says */ }
      sites.push({id: '', name, address, host, media: false, upload: false, download: false, addresses: [], blocked: [], ask: true});
      $('ws-new-name').value = ''; $('ws-new-address').value = '';
      draw();
    });
    load();
  });
})();
