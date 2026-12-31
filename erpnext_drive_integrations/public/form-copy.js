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
  const within = (ms, what) => Promise.race([what, wait(ms).then(() => { throw Error('too long'); })]);
  // The person this page was opened for. The server refuses the page under anybody else's sign-in.
  let who = '';
  const person = () => who || (who = frappe.session?.user || '');

  let stopped = false;
  async function post(name, body, more = {}) {
    const headers = { Accept: 'application/json', 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': String(frappe.csrf_token || '') };
    const r = await fetch(API + name, { method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'manual', headers, body: JSON.stringify(body), signal: AbortSignal.timeout(more.most || 60000) });
    if (r.status >= 400 && r.status < 500 && r.status !== 429) {
      const over = [401, 403].includes(r.status) || r.status === 400 && /CSRFTokenError/.test(await r.text().catch(() => ''));   // this page's sign-in is over
      if (over) stopped = true;
      return { code: over ? 'signed_out' : 'skipped' };
    }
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
  // id -> {base: as it was before the person's first touch, stamp: of which saved state, sent: what the server has, no: what it refused, at: when it was sent,
  // took: the key of the lost copy this form was opened from, until the server has a new one}
  const seen = new Map();
  const over = new Map();      // forms whose copy is needed no more, with `took`, until the server has heard it
  let timer = 0, first = 0, running = null, dropAt = 0, dropWait = EVERY;      // a drop that failed: 30 seconds later, then twice as long each time, at most 10 minutes
  const stamp = doc => String(doc.modified || '');
  const quiet = () => !frappe.request?.ajax_count;
  function soon(ms = AFTER) {
    if (stopped) return;
    if (!first) first = Date.now();
    clearTimeout(timer);
    timer = setTimeout(run, Math.max(0, Math.min(ms, first + EVERY - Date.now())));
  }
  function touched(e) {
    const doc = window.cur_frm?.doc;
    if (!e.isTrusted || stopped || opening || !doc || !person() || who === 'Guest') return;
    const key = id(doc.doctype, doc.name);
    // Taken before the touch does anything, so what a form's own scripts filled in at the start is no work of the person's.
    // After a save it is another document: taken anew.
    if (seen.get(key)?.stamp !== stamp(doc)) { try { seen.set(key, { base: JSON.stringify(content(doc)), stamp: stamp(doc), sent: null, no: null, at: 0 }); } catch (_) { return; } }
    soon();
  }
  for (const kind of ['pointerdown', 'keydown', 'paste', 'drop', 'input', 'change']) document.addEventListener(kind, touched, { capture: true, passive: true });
  function run() {
    if (running) { timer = setTimeout(run, 700); return; }
    // A rate or a tax that is being fetched belongs to the row: waited for, at most 15 seconds more.
    if (!quiet() && Date.now() - first < EVERY + 15000) { timer = setTimeout(run, 700); return; }
    first = 0;
    running = new Promise(done => {
      const go = () => look().catch(() => {}).then(done);
      if (window.requestIdleCallback) requestIdleCallback(go, { timeout: 2000 }); else setTimeout(go);
    }).then(() => { running = null; });
  }
  async function look() {
    const now = held();
    for (const [key, s] of [...seen]) {
      if (stopped) return;
      const doc = now.get(key);
      if (!doc || !doc.__unsaved) { seen.delete(key); if (s.sent) over.set(key, s.took); continue; }
      const text = JSON.stringify(content(doc));
      if (text.length > MOST && s.took) continue;       // too large for a copy: the one it was opened from is the newest there is
      if (text === s.base || text.length > MOST) { if (s.sent) { over.set(key, s.took); s.sent = s.took = null; } continue; }   // as before, or too large: no copy
      if (text === s.sent || text === s.no || s.no === true) continue;
      const left = s.at + EVERY - Date.now();
      if (left > 0) { setTimeout(soon, left, 0); continue; }
      await send(s, doc, text);
    }
    if (!over.size || stopped || Date.now() < dropAt) return;
    const gone = [...over.keys()];
    try { if ((await post('drop', { person: person(), window: own, forms: forms(gone), keys: [...over.values()].filter(Boolean) })).dropped) { gone.forEach(key => over.delete(key)); dropWait = EVERY; return; } } catch (_) { /* later */ }
    dropAt = Date.now() + dropWait;
    dropWait = Math.min(2 * dropWait, 600000);
  }
  // Of a saved document the copy says what the person changed: only that goes over the document as it is when the form is opened again.
  function changes(s, doc, now) {
    if (doc.__islocal || !s.base) return now;
    const was = JSON.parse(s.base), differ = (kind, a, b) => (now.fields[kind] || []).filter(f => (a[f] ?? '') !== (b[f] ?? ''));
    now.changed = differ(doc.doctype, now.values, was.values);
    now.gone = {};
    for (const [table, rows] of Object.entries(now.rows)) {
      const kind = frappe.meta.get_docfield(doc.doctype, table).options, before = new Map((was.rows[table] || []).map(r => [r.name, r]));
      for (const row of rows) if (before.has(row.name)) row.changed = differ(kind, row.values, before.get(row.name).values);
      now.gone[table] = [...before.keys()].filter(name => !rows.some(r => r.name === name));
      const same = rows.length === before.size && [...before.keys()].every((name, i) => rows[i].name === name && !rows[i].changed.length);
      if (!same) now.changed.push(table);
    }
    return now;
  }
  async function send(s, doc, text) {
    s.at = Date.now();
    let said;
    try {
      said = await post('keep', { person: person(), window: own, kind: doc.doctype, form: String(doc.name), new: !!doc.__islocal,
        base: doc.__islocal ? null : String(doc.modified || ''), content: changes(s, doc, JSON.parse(text)), took: s.took || over.get(id(doc.doctype, doc.name)) || null });
    } catch (_) { setTimeout(soon, EVERY, 0); return; }
    if (said.kept) { s.sent = text; s.took = null; over.delete(id(doc.doctype, doc.name)); return; }
    if (said.code === 'left_out') s.no = true;
    else if (['no_right', 'too_big', 'saved', 'bad_request', 'skipped'].includes(said.code)) s.no = text;
    else setTimeout(soon, EVERY, 0);
  }
  setInterval(() => {
    if (stopped || running || !seen.size && !over.size) return;
    const now = held();
    if (over.size && Date.now() >= dropAt || [...seen].some(([key, s]) => s.sent && !now.get(key)?.__unsaved)) soon(0);
  }, 5000);
  // The page's own save names its copy, so the server drops it with the save, even if the answer never comes back.
  jQuery(document).ajaxSend((_e, xhr, options) => {
    if (!seen.size || !/frappe\.desk\.form\.save\.savedocs/.test(options.url || '')) return;
    try {
      const doc = JSON.parse(new URLSearchParams(options.data).get('doc'));
      const s = seen.get(id(doc.doctype, doc.name));
      if (s) xhr.setRequestHeader('X-Form-Copy', [own, encodeURIComponent(doc.doctype), encodeURIComponent(doc.name), s.took || ''].join('|'));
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
    const all = [...new Set([...seen.keys(), ...over.keys()])], keys = [...[...seen.values()].map(s => s.took), ...over.values()].filter(Boolean);
    // `leave`: a copy that is still on its way is refused when it arrives.
    if (all.length) await Promise.race([post('drop', { person: person(), window: own, forms: forms(all), keys, leave: true }).catch(() => {}), wait(1500)]);
    seen.clear();
  }
  // Nothing goes when the page itself goes: the PC may be shutting down, the client may be updating, the browser may be closed for the person.
  // Giving up is the person's own press only, and the Desk says so with forget().

  // ---------- open one again ----------
  const field = (kind, name) => frappe.meta.get_docfield(kind, name);
  // What the copy holds goes into the form; into a saved document only what the person had changed, a table's rows by their names. A field the
  // copy was not allowed to hold keeps the saved document's own value; a field that was empty in the form is empty again.
  function fill(doc, head) {
    const { fields, values, rows, changed, gone } = head.content;
    const put = (to, kind, from, fresh, only) => {
      for (const name of only || fields[kind] || []) {
        if (TABLES.includes(field(kind, name)?.fieldtype)) continue;
        if (from[name] !== undefined) to[name] = from[name]; else if (!fresh) to[name] = null;
      }
    };
    put(doc, doc.doctype, values, head.new, changed);
    for (const [table, kept] of Object.entries(rows)) {
      const kind = field(doc.doctype, table)?.options, saved = new Map((doc[table] || []).map(r => [r.name, r]));
      if (!kind || changed && !changed.includes(table)) continue;
      const list = [], names = new Set([...kept.map(one => one.name), ...(gone?.[table] || [])]);
      for (const one of kept) {
        const there = saved.get(one.name);
        if (!there && !one.new && one.changed && !one.changed.length) continue;     // taken out by somebody meanwhile, and not changed here
        const row = there || { doctype: kind, name: one.name, parent: doc.name, parenttype: doc.doctype, parentfield: table, docstatus: 0, __islocal: 1, __unsaved: 1 };
        put(row, kind, one.values, !there, there && one.changed);
        list.push(row);
      }
      for (const row of doc[table] || []) if (!names.has(row.name)) list.push(row);      // added by somebody meanwhile
      for (const name of gone?.[table] || []) delete window.locals[kind]?.[name];
      list.forEach((row, i) => { row.idx = i + 1; });
      doc[table] = list;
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
  const shows = name => window.cur_frm?.docname === name && frappe.get_route()?.[0] === 'Form';
  // Whether the form shows and nothing of it is being fetched any more.
  async function settled(name, most) {
    for (let still = 0, end = Date.now() + most; Date.now() < end;) {
      await wait(100);
      still = quiet() && shows(name) && !window.cur_frm.cscript?.is_onload ? still + 1 : 0;
      if (still >= 8) return true;
    }
    return false;
  }
  // Puts back until the form shows what was left and nothing can change it any more.
  async function asLeft(name, was, left) {
    for (let turn = 0; turn < 4; turn++) {
      const calm = await settled(name, left(turn ? 5000 : 20000));
      if (!shows(name)) return false;
      if (!putBack(window.cur_frm.doc, was) && calm) return true;
      window.cur_frm.refresh_fields();
    }
    return false;
  }
  // A form that could not be shown as it was left must not be saved by mistake: it leaves the screen and the page. The copy stays.
  async function takeOff(kind, name) {
    const doc = window.locals?.[kind]?.[name], page = window.cur_frm?.docname === name ? jQuery(window.cur_frm.wrapper) : null;
    const there = () => shows(name) || !!page && frappe.container?.page === page[0];
    seen.delete(id(kind, name));
    if (doc) doc.__unsaved = 0;
    try {
      if (page) removeEventListener('beforeunload', window.cur_frm.beforeUnloadListener, { capture: true });
      if (there()) { void frappe.set_route('List', kind); for (let i = 0; i < 30 && there(); i++) await wait(100); }
      if (there()) page?.hide();      // the list does not come either: nothing can be saved here until the page is new
      frappe.model.remove_from_locals(kind, name);
    } catch (_) { /* then the page is loaded anew */ }
    if (there() || window.locals?.[kind]?.[name]) setTimeout(() => location.assign('/desk'), 0);
  }
  const type = kind => Promise.race([new Promise(r => frappe.model.with_doctype(kind, r)), wait(20000)]).then(() => !!frappe.get_meta(kind));
  let opening = false;
  addEventListener('keydown', e => { if (opening) { e.preventDefault(); e.stopImmediatePropagation(); } }, { capture: true });     // no Ctrl+S before it is right
  // 'open': the form shows as it was left; 'gone': there is nothing to open for this person any more; 'failed': not now, the copy is kept.
  // The old copy stays until the server has a new one of this page, or the save: it goes in the same step. Meanwhile the page holds a lock of
  // its key, so nobody is asked about it.
  // Nothing is waited for longer than 30 seconds, and all of it not longer than a minute. Then screen and keys are free again.
  async function open(key) {
    if (stopped || opening || !person()) return 'failed';
    let head, right = false, put = false;
    const end = Date.now() + 60000, left = most => Math.max(0, Math.min(most, end - Date.now()));
    try { head = await post('show', { key, live: await within(5000, live()) }, { most: 30000 }); } catch (_) { return 'failed'; }
    if (head.code === 'gone') return 'gone';
    const { kind, name } = head;
    if (!kind || window.locals?.[kind]?.[name]?.__unsaved) return 'failed';     // the second: open and changed in this page already
    opening = true;
    frappe.dom.freeze();
    try {
      if (!(await type(kind))) return 'failed';
      let doc, base = '';
      if (head.new) {
        doc = { doctype: kind, name, docstatus: 0, owner: person(), __islocal: 1, __unsaved: 1 };
        (frappe.model.docinfo[kind] = frappe.model.docinfo[kind] || {})[name] = {};
      } else {
        frappe.model.clear_doc(kind, name);     // the document as it is saved now, then what the person had changed
        doc = await within(left(30000), frappe.model.with_doc(kind, name));
        if (!doc) return 'failed';
        base = JSON.stringify(content(doc));
        doc.modified = head.base;               // changed by somebody meanwhile: Frappe says so when it is saved
        doc.__unsaved = 1;
      }
      put = true;
      fill(doc, head);
      frappe.model.add_to_locals(doc);
      const was = photo(doc);
      await within(left(30000), frappe.set_route('Form', kind, name));
      if (!(await asLeft(name, was, left))) return 'failed';
      window.cur_frm.dirty();
      seen.set(id(kind, name), { base, stamp: stamp(window.cur_frm.doc), sent: 'opened', no: null, at: 0, took: key });
      await within(5000, new Promise(r => { try { navigator.locks.request(LOCK + key, { ifAvailable: true }, () => { r(); return new Promise(() => {}); }).catch(r); } catch (_) { r(); } })).catch(() => {});
      right = true;
      return 'open';
    } catch (_) { return 'failed'; } finally {
      if (put && !right) await takeOff(kind, name);
      opening = false;
      frappe.dom.unfreeze();
      if (right) soon(0);
    }
  }
  window.__formCopy = { open, forget, unsaved, live };

  // ---------- the business system in a window of its own, without the Desk ----------
  function bar(words, buttons) {
    document.getElementById('form-copy-ask')?.remove();
    const box = document.createElement('div'), text = document.createElement('span');
    box.id = 'form-copy-ask';
    box.setAttribute('role', 'status');
    box.style.cssText = 'position:fixed;left:50%;top:8px;transform:translateX(-50%);z-index:1090;display:flex;gap:10px;align-items:center;max-width:calc(100vw - 32px);' +
      'padding:8px 12px;border-radius:8px;background:#1f2937;color:#fff;font:14px/1.4 system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.25)';
    text.textContent = words;
    box.append(text, ...Object.entries(buttons).map(([label, go]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = label;
      b.style.cssText = 'flex:none;padding:4px 12px;border:0;border-radius:6px;background:#fff;color:#1f2937;font:inherit;font-weight:600;cursor:pointer';
      b.onclick = () => { box.remove(); void go(); };
      return b;
    }));
    document.body.append(box);
  }
  async function ask() {
    let lost;
    try { lost = (await post('newest', { live: await live() })).lost; } catch (_) { return; }
    if (!lost) return;
    bar(lost.type + ' not saved. Open it again?', {
      Open: async () => {
        const said = await open(lost.key);
        if (said === 'open') return ask();
        if (said === 'gone') return bar("It can't be opened any more.", { OK: ask });
        bar('It did not open. Try again later.', { OK() {} });
      },
      Delete: async () => { try { await post('drop', { keys: [lost.key] }); } catch (_) { return; } return ask(); },
    });
  }
  if (window.self === window.top) jQuery(() => setTimeout(() => { if (person() && who !== 'Guest') void ask(); }, 2500));
})();
