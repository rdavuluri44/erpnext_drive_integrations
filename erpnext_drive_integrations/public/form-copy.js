// The private copy of an unsaved form (docs/guides/desk-portal.md). While a person changes a form of the business system, the page sends what
// stands in it to the server, in the background and at most every 30 seconds, for the case that the sign-in ends before they saved. Next time
// the Desk asks "<Form> not saved. Open it again?"; nothing of a copy is ever kept in the browser. Written with AI assistance (Claude).
(() => {
  'use strict';
  if (window.__formCopy || !window.frappe || !window.jQuery || !window.crypto?.getRandomValues) return;
  const API = '/api/method/erpnext_drive_integrations.form_copy.api.', LOCK = 'form-copy-';
  const AFTER = 5000, EVERY = 30000, MOST = 2000000;
  const TABLES = ['Table', 'Table MultiSelect'];
  const NO_VALUE = ['Section Break', 'Column Break', 'Tab Break', 'HTML', 'Button', 'Image', 'Fold', 'Heading'];
  const SKIP = [...NO_VALUE, 'Password', 'Signature'];
  // This page's own name, made up anew each time a page loads. The browser holds a lock of that name while the page is open: so a page
  // that asks which forms were lost knows which windows are still there.
  const own = [...crypto.getRandomValues(new Uint8Array(16))].map(n => n.toString(16).padStart(2, '0')).join('');
  try { navigator.locks.request(LOCK + own, () => new Promise(() => {})).catch(() => {}); } catch (_) { /* then this sign-in's windows count as open */ }
  const live = async () => {
    try { return (await navigator.locks.query()).held.map(l => l.name).filter(n => n.startsWith(LOCK)).map(n => n.slice(LOCK.length)); } catch (_) { return null; }
  };
  const wait = ms => new Promise(r => setTimeout(r, ms));
  // The person this page was opened for. The server refuses the page under anybody else's sign-in.
  let who = '';
  const person = () => who || (who = frappe.session?.user || '');

  let stopped = false;
  async function post(name, body, more = {}) {
    const headers = { Accept: 'application/json', 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': String(frappe.csrf_token || '') };
    const r = await fetch(API + name, { method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'manual', headers, body: JSON.stringify(body), ...more });
    if (r.status >= 400 && r.status < 500 && r.status !== 429) { stopped = true; return { code: 'signed_out' }; }   // this page's sign-in is over
    if (!r.ok) throw Error('no answer');
    const said = (await r.json()).message || {};
    if (['other_person', 'not_own_sign_in', 'off'].includes(said.code)) stopped = true;
    return said;
  }

  // ---------- what stands in a form ----------
  const allowed = (kind, perm) => (frappe.get_meta(kind)?.fields || []).filter(df => !SKIP.includes(df.fieldtype) && !df.is_virtual &&
    (!df.permlevel || (perm[df.permlevel]?.read && perm[df.permlevel]?.write)));
  const plain = v => ['string', 'number', 'boolean'].includes(typeof v);
  function content(doc) {
    const perm = frappe.perm.get_perm(doc.doctype, doc) || [], main = allowed(doc.doctype, perm);
    const out = { fields: { [doc.doctype]: main.map(df => df.fieldname) }, values: {}, rows: {} };
    const values = (kind, from) => Object.fromEntries(out.fields[kind].filter(f => plain(from[f])).map(f => [f, from[f]]));
    for (const df of main) {
      if (!TABLES.includes(df.fieldtype) || !frappe.get_meta(df.options)) continue;
      out.fields[df.options] = allowed(df.options, perm).map(d => d.fieldname);
      out.rows[df.fieldname] = (doc[df.fieldname] || []).map(row => ({ name: String(row.name), new: !!row.__islocal, values: values(df.options, row) }));
    }
    out.values = values(doc.doctype, doc);
    return out;
  }
  const id = (kind, name) => kind + '\n' + name;
  const forms = keys => keys.map(k => k.split('\n'));
  // Every form this page holds, also those behind the one that shows.
  function held() {
    const out = new Map();
    for (const page of Object.values(frappe.views?.formview || {})) {
      const frm = page?.frm;
      if (!frm) continue;
      for (const name of new Set([...Object.keys(frm.opendocs || {}), frm.docname])) {
        const doc = name && window.locals?.[frm.doctype]?.[name];
        if (doc) out.set(id(frm.doctype, name), doc);
      }
    }
    return out;
  }

  // ---------- while the person types ----------
  // id -> {base: as it was before the person's first touch, sent: what the server has, no: what it refused, at: when it was sent}
  const seen = new Map();
  let timer = 0, first = 0, running = null;
  const quiet = () => !frappe.request?.ajax_count;
  function soon(ms = AFTER) {
    if (stopped) return;
    if (!first) first = Date.now();
    clearTimeout(timer);
    timer = setTimeout(run, Math.max(0, Math.min(ms, first + EVERY - Date.now())));
  }
  function touched(e) {
    const doc = window.cur_frm?.doc;
    if (!e.isTrusted || stopped || !doc || !person() || who === 'Guest') return;
    const key = id(doc.doctype, doc.name);
    // Taken before the touch does anything, so what a form's own scripts filled in at the start is no work of the person's.
    if (!seen.has(key)) { try { seen.set(key, { base: JSON.stringify(content(doc)), sent: null, no: null, at: 0 }); } catch (_) { return; } }
    soon();
  }
  for (const kind of ['pointerdown', 'keydown', 'paste', 'drop', 'input', 'change']) document.addEventListener(kind, touched, { capture: true, passive: true });
  function run() {
    if (running) return;
    // A rate or a tax that is being fetched belongs to the row: waited for, at most 15 seconds more.
    if (!quiet() && Date.now() - first < EVERY + 15000) { timer = setTimeout(run, 700); return; }
    first = 0;
    running = new Promise(done => {
      const go = () => look().catch(() => {}).then(done);
      if (window.requestIdleCallback) requestIdleCallback(go, { timeout: 2000 }); else setTimeout(go);
    }).then(() => { running = null; });
  }
  async function look() {
    const now = held(), gone = [];
    for (const [key, s] of [...seen]) {
      if (stopped) return;
      const doc = now.get(key);
      if (!doc || !doc.__unsaved) { seen.delete(key); if (s.sent) gone.push(key); continue; }
      const text = JSON.stringify(content(doc));
      if (text === s.base || text.length > MOST) { if (s.sent) { gone.push(key); s.sent = null; } continue; }   // as before, or too large: no copy
      if (text === s.sent || text === s.no || s.no === true) continue;
      const left = s.at + EVERY - Date.now();
      if (left > 0) { setTimeout(soon, left, 0); continue; }
      await send(s, doc, text);
    }
    if (gone.length && !stopped) await post('drop', { person: person(), window: own, forms: forms(gone) }).catch(() => {});
  }
  async function send(s, doc, text) {
    s.at = Date.now();
    let said;
    try {
      said = await post('keep', { person: person(), window: own, kind: doc.doctype, form: String(doc.name), new: !!doc.__islocal,
        base: doc.__islocal ? null : String(doc.modified || ''), content: JSON.parse(text) });
    } catch (_) { setTimeout(soon, EVERY, 0); return false; }
    if (said.kept) { s.sent = text; return true; }
    if (said.code === 'left_out') s.no = true;
    else if (['no_right', 'too_big', 'saved', 'bad_request'].includes(said.code)) s.no = text;
    else setTimeout(soon, EVERY, 0);
    return false;
  }
  setInterval(() => {
    if (stopped || running || !seen.size) return;
    const now = held();
    if ([...seen].some(([key, s]) => s.sent && !now.get(key)?.__unsaved)) soon(0);
  }, 5000);
  // The page's own save names its copy, so the server drops it with the save, even if the answer never comes back.
  jQuery(document).ajaxSend((_e, xhr, options) => {
    if (!seen.size || !/frappe\.desk\.form\.save\.savedocs/.test(options.url || '')) return;
    try {
      const doc = JSON.parse(new URLSearchParams(options.data).get('doc'));
      if (seen.has(id(doc.doctype, doc.name))) xhr.setRequestHeader('X-Form-Copy', [own, encodeURIComponent(doc.doctype), encodeURIComponent(doc.name)].join('|'));
    } catch (_) { /* then the page drops it when the form is saved */ }
  });

  // ---------- the page goes ----------
  function unsaved() {
    const now = held();
    return [...seen].some(([key, s]) => {
      const doc = now.get(key);
      if (!doc?.__unsaved) return false;
      try { return JSON.stringify(content(doc)) !== s.base; } catch (_) { return true; }
    });
  }
  // The person was asked and gives the unsaved work up: every copy of this page goes, before the page does.
  async function forget() {
    stopped = true;
    clearTimeout(timer);
    await Promise.race([running, wait(1000)]);
    if (seen.size) await Promise.race([post('drop', { person: person(), window: own, forms: null }).catch(() => {}), wait(1500)]);
    seen.clear();
  }
  // Nobody clicked: the sign-in is over, or it was ended in another window (session.js, the Desk).
  function leftAlone() {
    try {
      for (let w = window; ; w = w.parent) {
        if (w.__cloudLeftAlone || w.__cloudSigningOut) return true;
        if (w === w.parent) return false;
      }
    } catch (_) { return false; }
  }
  addEventListener('pagehide', () => {
    if (stopped || leftAlone()) return;
    // Only the form that shows: the browser asked about that one. After the sign-in has ended the server refuses, and the copy stays.
    const doc = window.cur_frm?.doc, key = doc && id(doc.doctype, doc.name);
    if (key && seen.has(key) && (seen.get(key).sent || running)) post('drop', { person: person(), window: own, forms: forms([key]) }, { keepalive: true }).catch(() => {});
  });

  // ---------- open one again ----------
  const field = (kind, name) => frappe.meta.get_docfield(kind, name);
  // What the copy holds goes into the form. A field the copy was not allowed to hold keeps the saved document's own value; a field that
  // was empty in the form is empty again.
  function fill(doc, head) {
    const { fields, values, rows } = head.content;
    const put = (to, kind, from, fresh) => {
      for (const name of fields[kind] || []) {
        if (TABLES.includes(field(kind, name)?.fieldtype)) continue;
        if (from[name] !== undefined) to[name] = from[name]; else if (!fresh) to[name] = null;
      }
    };
    put(doc, doc.doctype, values, head.new);
    for (const [table, kept] of Object.entries(rows)) {
      const kind = field(doc.doctype, table)?.options, saved = new Map((doc[table] || []).map(r => [r.name, r]));
      if (!kind) continue;
      doc[table] = kept.map((one, i) => {
        const row = saved.get(one.name) || { doctype: kind, name: one.name, parent: doc.name, parenttype: doc.doctype, parentfield: table, docstatus: 0, __islocal: 1, __unsaved: 1 };
        put(row, kind, one.values, !saved.has(one.name));
        row.idx = i + 1;
        return row;
      });
    }
  }
  function photo(doc) {
    const values = d => Object.fromEntries((frappe.get_meta(d.doctype)?.fields || []).filter(df => ![...NO_VALUE, ...TABLES].includes(df.fieldtype)).map(df => [df.fieldname, d[df.fieldname]]));
    const tables = frappe.get_meta(doc.doctype).fields.filter(df => TABLES.includes(df.fieldtype)).map(df => df.fieldname);
    return { values: values(doc), rows: Object.fromEntries(tables.map(t => [t, (doc[t] || []).map(r => ({ row: { ...r }, values: values(r) }))])) };
  }
  // The form's own scripts run when it shows and may set prices, dates or taxes anew: what the person left is put back, rows and sums
  // together, without calling a script. Answers whether something was different.
  function putBack(doc, was) {
    let other = false;
    const put = (to, values) => {
      for (const [name, v] of Object.entries(values)) {
        if ((to[name] ?? '') === (v ?? '')) continue;
        other = true;
        if (v === undefined) delete to[name]; else to[name] = v;
      }
    };
    put(doc, was.values);
    for (const [table, rows] of Object.entries(was.rows)) {
      const kind = field(doc.doctype, table).options, now = doc[table] || [], at = window.locals[kind] = window.locals[kind] || {};
      if (now.length !== rows.length || now.some((r, i) => r.name !== rows[i].row.name)) other = true;
      for (const r of now) if (!rows.some(x => x.row.name === r.name)) delete at[r.name];
      doc[table] = rows.map(({ row, values }, i) => {
        const to = at[row.name] || (at[row.name] = { ...row });
        put(to, values);
        to.idx = i + 1;
        return to;
      });
    }
    return other;
  }
  const shows = name => window.cur_frm?.docname === name;
  async function settled(name) {
    for (let still = 0, end = Date.now() + 20000; still < 8 && Date.now() < end;) {
      await wait(100);
      still = quiet() && shows(name) && !window.cur_frm.cscript?.is_onload ? still + 1 : 0;
    }
    return shows(name);
  }
  const type = kind => Promise.race([new Promise(r => frappe.model.with_doctype(kind, r)), wait(20000)]).then(() => !!frappe.get_meta(kind));
  // Answers whether the form shows as it was left. The old copy goes only when this page has one of its own.
  async function open(key) {
    if (stopped || !person()) return false;
    const head = await post('show', { key, live: await live() });
    if (!head.kind) return false;
    const { kind, name } = head;
    if (window.locals?.[kind]?.[name]?.__unsaved) return false;     // open and changed in this page already
    frappe.dom.freeze();
    try {
      if (!(await type(kind))) return false;
      let doc;
      if (head.new) {
        doc = { doctype: kind, name, docstatus: 0, owner: person(), __islocal: 1, __unsaved: 1 };
        (frappe.model.docinfo[kind] = frappe.model.docinfo[kind] || {})[name] = {};
      } else {
        frappe.model.clear_doc(kind, name);     // the document as it is saved now, then what the person had changed
        doc = await frappe.model.with_doc(kind, name).catch(() => null);
        if (!doc) return false;
        doc.modified = head.base;               // changed by somebody meanwhile: Frappe says so when it is saved
        doc.__unsaved = 1;
      }
      fill(doc, head);
      frappe.model.add_to_locals(doc);
      const was = photo(doc);
      await frappe.set_route('Form', kind, name);
      if (!(await settled(name))) return false;
      for (let turn = 0; turn < 3 && putBack(doc, was); turn++) { window.cur_frm.refresh_fields(); await settled(name); }
      window.cur_frm.dirty();
      const s = { base: '', sent: null, no: null, at: 0 };
      seen.set(id(kind, name), s);
      if (await send(s, doc, JSON.stringify(content(doc)))) await post('drop', { keys: [key] }).catch(() => {});
      return true;
    } catch (_) { return false; } finally { frappe.dom.unfreeze(); }
  }
  window.__formCopy = { open, forget, unsaved, live };

  // ---------- the business system in a window of its own, without the Desk ----------
  async function ask() {
    let lost;
    try { lost = (await post('newest', { live: await live() })).lost; } catch (_) { return; }
    if (!lost) return;
    const bar = document.createElement('div'), text = document.createElement('span');
    bar.id = 'form-copy-ask';
    bar.setAttribute('role', 'status');
    bar.style.cssText = 'position:fixed;left:50%;top:8px;transform:translateX(-50%);z-index:1090;display:flex;gap:10px;align-items:center;max-width:calc(100vw - 32px);' +
      'padding:8px 12px;border-radius:8px;background:#1f2937;color:#fff;font:14px/1.4 system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.25)';
    text.textContent = lost.type + ' not saved. Open it again?';
    const button = (label, go) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = label;
      b.style.cssText = 'flex:none;padding:4px 12px;border:0;border-radius:6px;background:#fff;color:#1f2937;font:inherit;font-weight:600;cursor:pointer';
      b.onclick = async () => {
        bar.remove();
        let done = false;
        try { done = await go(); } catch (_) { /* asked again next time */ }
        if (done !== false) void ask();
      };
      return b;
    };
    bar.append(text, button('Open', () => open(lost.key)), button('Delete', () => post('drop', { keys: [lost.key] })));
    document.body.append(bar);
  }
  if (window.self === window.top) jQuery(() => setTimeout(() => { if (person() && who !== 'Guest') void ask(); }, 2500));
})();
