// "Report error" (CONTRACT.md 24, docs/guides/report-error.md): what the Desk says of it, the words on the grey picture, and the reports that wait until the ERP has
// them. The grey rule itself is the repository's one file (error_reports/grey.json, read by grey.js); here is none of our own. No Electron in this file.
// Written with AI assistance (Claude).
'use strict';
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');

const MINUTE = 60000, DAY = 24 * 60 * MINUTE, WEEK = 7 * DAY;
const KEPT = 5, LABELS = 32, NAMES = 200, MESSAGE = 300, SIDE = 8192;
const PICTURE = 2 << 20, LOG = 256 * 1024;
const TRIES = [1, 5, 15, 60].map(n => n * MINUTE);
const KINDS = ['page_not_open', 'sign_in_failed', 'start_failed', 'other'];
const ID = /^[0-9a-f]{32}$/, PAGE = /^[a-z0-9_.-]{2,60}$/, CODE = /^[A-Z][A-Z0-9_]{2,39}$/;
const NEVER = new Set(['bad_request', 'too_big', 'id_taken']);      // the ERP will not take this one, however often it comes

const isBox = b => Array.isArray(b) && b.length === 4 && b.every(n => Number.isInteger(n) && Math.abs(n) <= 100000) && b[2] > 0 && b[3] > 0;
const inside = (b, width, height) => isBox(b) && b[0] >= 0 && b[1] >= 0 && b[0] + b[2] <= width && b[1] + b[3] <= height;

// What the Desk says, or null. Nothing it says can uncover anything (`words`).
function parse(o) {
  if (!o || typeof o !== 'object' || Array.isArray(o) || typeof o.id !== 'string' || !ID.test(o.id) || !KINDS.includes(o.kind) || typeof o.page !== 'string' || !PAGE.test(o.page)) return null;
  const code = o.code ?? '', message = o.message ?? '';
  if (typeof code !== 'string' || (code && !CODE.test(code)) || typeof message !== 'string' || message.length > 2000) return null;
  const names = Array.isArray(o.names) ? o.names.filter(n => typeof n === 'string' && n.length <= 80).slice(0, NAMES) : [];
  return { id: o.id, kind: o.kind, page: o.page, code, message, names, all: o.all, boxes: o.boxes, message_box: o.message_box, labels: o.labels };
}

// What stands on the picture, which is grey all over: the fixed words and the covered sentence, drawn again as text. Everything is covered for every call, whatever `page`, `all` and
// `boxes` say, until a page needs more: so no picture of a page is ever taken.
function words(call, message, grey, width, height) {
  const labels = Array.isArray(call.labels) && call.labels.length <= LABELS ? call.labels : [];
  const out = labels.filter(l => l && grey.label(l.text) && inside(l.box, width, height)).map(l => ({ text: l.text, box: l.box }));
  if (message && inside(call.message_box, width, height)) out.push({ text: message, box: call.message_box });
  return out;
}

// Runs in an empty page that nobody sees: a grey picture with the words drawn as text, as a data address. A word never leaves its box.
function drawGrey(width, height, words) {
  const c = document.createElement('canvas'), g = c.getContext('2d');
  c.width = width;
  c.height = height;
  g.fillStyle = '#9a9a9a';
  g.fillRect(0, 0, width, height);
  for (const { text, box: [x, y, w, h] } of words) {
    g.save();
    g.beginPath();
    g.rect(x, y, w, h);
    g.clip();
    g.fillStyle = '#fff';
    g.fillRect(x, y, w, h);
    g.fillStyle = '#111';
    g.textBaseline = 'top';
    let size = Math.max(9, Math.min(h * 0.7, 40)), lines = [];
    for (; ; size--) {
      g.font = `${size}px "Segoe UI", sans-serif`;
      lines = [];
      for (const word of text.split(' ')) {
        const last = lines.length - 1, more = last < 0 ? word : lines[last] + ' ' + word;
        if (last >= 0 && g.measureText(more).width <= w - 4) lines[last] = more; else lines.push(word);
      }
      if (size <= 9 || (lines.length * size * 1.25 <= h && lines.every(l => g.measureText(l).width <= w - 4))) break;
    }
    lines.forEach((l, n) => g.fillText(l, x + 2, y + 1 + n * size * 1.25));
    g.restore();
  }
  return c.toDataURL('image/jpeg', 0.85);
}

// The newest whole lines that fit.
function newest(text, most) {
  const bytes = Buffer.from(text, 'utf8');
  if (bytes.length <= most) return text;
  const cut = bytes.toString('utf8', bytes.length - most);
  return cut.slice(cut.indexOf('\n') + 1);
}

class Reports {
  #waiting = []; #timer = null; #busy = false; #tries = 0; #until = 0; #ended = false; #key = null; #more = false;
  // {folder, now, grey, version, name, who() -> Promise of {user, names, ...} of the person signed in, or null; post(call, body, who) -> Promise of the ERP's answer, or null; tell({id, state, case}) -> whether the Desk was there to hear it; log(text)}
  constructor(start) {
    Object.assign(this, start);
    let names = [];
    try { names = fs.readdirSync(this.folder); } catch { /* none yet */ }
    try { const k = fs.readFileSync(path.join(this.folder, 'key'), 'utf8'); if (/^[0-9a-f]{64}$/.test(k)) this.#key = Buffer.from(k, 'hex'); } catch { /* none yet, or it is gone */ }
    for (const n of names) {
      if (n === 'key' && this.#key) continue;
      const r = this.#key && /^[0-9a-f]{32}\.json$/.test(n) ? this.#read(n) : null;
      if (r) this.#waiting.push(r); else this.#remove(n);      // without the key nobody can tell whose it is
    }
    this.#waiting.sort((a, b) => a.at - b.at);
  }

  #read(name) {
    try {
      const r = JSON.parse(fs.readFileSync(path.join(this.folder, name), 'utf8'));
      return ID.test(r.report.id) && name === r.report.id + '.json' && /^[0-9a-f]{64}$/.test(r.whose) && Number.isFinite(r.at) && typeof r.case === 'string' && r.parts && typeof r.parts === 'object' ? r : null;
    } catch { return null; }
  }
  #remove(name) { try { fs.rmSync(path.join(this.folder, name), { force: true }); } catch { /* looked at again at the next start */ } }
  #write(name, text) { const file = path.join(this.folder, name); fs.writeFileSync(file + '.new', text); fs.renameSync(file + '.new', file); }
  #keep(r) { try { this.#write(r.report.id + '.json', JSON.stringify(r)); } catch { this.log('report: could not be kept'); } }      // it is sent all the same, while the program runs
  #drop(r) { this.#waiting = this.#waiting.filter(x => x !== r); this.#remove(r.report.id + '.json'); }
  // No name, and no plain hash of one: that could be guessed.
  #whose(user) { return crypto.createHmac('sha256', this.#key).update(user.toLowerCase(), 'utf8').digest('hex'); }
  #mine(user) { if (!this.#key || !user) return []; const whose = this.#whose(user); return this.#waiting.filter(r => r.whose === whose); }

  // How many of this person's the ERP does not have yet.
  unsent(user) { return this.#mine(user).filter(r => !r.case && !r.failed).length; }

  // The sentence once more by the names we know: the Desk may have missed one.
  sentence(call, person) {
    if (!call.message) return '';
    return this.grey.sentence(call.message, [], [person.user, ...person.names, ...call.names]).replace(/[\0-\x1F\x7F-\x9F\u2028\u2029]+/g, ' ').trim().slice(0, MESSAGE).trim();
  }

  // picture: covered already, or null. log: our own, as it stands in the file.
  take(call, person, picture, log) {
    if (this.#waiting.some(r => r.report.id === call.id)) return;      // the same press
    // One too many is told to the person who presses; what waits already, also another person's, stays.
    if (this.unsent(person.user) >= KEPT) { this.log('report: too many wait, not taken'); this.tell({ id: call.id, state: 'failed', case: '' }); return; }
    if (!this.#key) {
      this.#key = crypto.randomBytes(32);
      try { fs.mkdirSync(this.folder, { recursive: true }); this.#write('key', this.#key.toString('hex')); } catch { this.log('report: could not be kept'); }
    }
    const message = this.sentence(call, person), text = newest(this.grey.log(log, [person.user, ...person.names, ...call.names]), LOG), parts = {};
    if (picture && picture.length <= PICTURE) parts.picture = picture.toString('base64');
    if (text) parts.log = Buffer.from(text, 'utf8').toString('base64');
    const report = { v: 1, id: call.id, client: 'windows', name: this.name, version: this.version, kind: call.kind, page: call.page, ...(call.code ? { code: call.code } : {}), ...(message ? { message } : {}) };
    const r = { at: this.now(), whose: this.#whose(person.user), case: '', report, parts };
    this.#waiting.push(r);
    this.#keep(r);
    this.log('report: taken');
    this.soon();
  }

  soon() { this.#tries = 0; this.#more = this.#busy; this.#plan(0); }
  #plan(ms) {
    clearTimeout(this.#timer);
    if (!this.#waiting.length || this.#ended) return;
    this.#timer = setTimeout(() => this.send(), Math.max(ms, this.#until - this.now()));
    if (this.#timer.unref) this.#timer.unref();
  }
  ends() { this.#ended = true; clearTimeout(this.#timer); }

  async send() {
    if (this.#busy || this.#ended) return;
    this.#busy = true;
    let done = false;
    try { done = await this.#all(); } catch { /* no answer: again later */ }
    this.#busy = false;
    const more = this.#more;      // one came while we sent
    this.#more = false;
    this.#plan(more && done ? 0 : TRIES[Math.min(this.#tries++, TRIES.length - 1)]);
  }
  // The Desk has loaded: the person hears of each report whose end no Desk has heard yet.
  async back() {
    const who = await this.who();
    if (!who) return;
    for (const r of this.#mine(who.user)) if (r.case || r.failed) await this.#end(r); else await this.#say(r, 'waiting');
  }
  // To its own person only: an answer can take a minute, and somebody else may be in by now. tell() says whether a Desk was there to hear it.
  async #say(r, state) {
    let who = null;
    try { who = await this.who(); } catch { /* nobody that we know */ }
    if (!who || this.#whose(who.user) !== r.whose) return false;
    return r.told || !!this.tell({ id: r.report.id, state, case: r.case });
  }
  // Told once, and kept until then.
  async #end(r) {
    if (!r.told && await this.#say(r, r.failed ? 'failed' : 'sent')) r.told = true;
    if (r.told && !Object.keys(r.parts).length) this.#drop(r); else this.#keep(r);
    return r.told;
  }
  async #fails(r) { Object.assign(r, { failed: true, parts: {}, at: this.now() }); return this.#end(r); }

  // Everything of the person who is signed in now, and nothing of anybody else. False: later again.
  async #all() {
    const old = () => this.#waiting.filter(x => Math.abs(this.now() - x.at) > WEEK), who = await this.who(), mine = who ? this.#mine(who.user) : [];
    for (const r of old()) { this.log('report: too old'); if (mine.includes(r) && !r.case && !r.failed) await this.#fails(r); else this.#drop(r); }
    if (!who) return false;
    // Every case first, then the pictures and logs: one that is stuck holds up no newer one.
    let good = true;
    for (const r of this.#mine(who.user)) good = (await (r.case || r.failed ? this.#end(r) : this.#opens(r, who))) && good;
    for (const r of this.#mine(who.user)) if (r.case) good = (await this.#parts(r, who)) && good;
    return good;
  }
  async #opens(r, who) {
    const ago_s = Math.max(0, Math.min(604800, Math.round((this.now() - r.at) / 1000))), said = await this.#ask('open', { report: JSON.stringify({ ...r.report, ago_s }) }, who);
    if (said.ok !== true && NEVER.has(said.code)) { this.log('report: refused, ' + said.code); return this.#fails(r); }
    if (said.ok !== true || typeof said.case !== 'string' || !said.case || said.case.length > 32) { await this.#say(r, 'waiting'); return false; }
    r.case = said.case;
    this.#keep(r);
    this.log('report: sent');
    return this.#end(r);
  }
  async #parts(r, who) {
    const { id } = r.report;
    for (const part of Object.keys(r.parts)) {
      const sha256 = crypto.createHash('sha256').update(Buffer.from(r.parts[part], 'base64')).digest('hex'), said = await this.#ask('attach', { id, part, sha256, data: r.parts[part] }, who);
      if (said.ok !== true && !NEVER.has(said.code) && this.now() - r.at < 2 * DAY) return false;      // the ERP takes a part until a day after the case
      if (said.ok !== true) this.log(`report: without its ${part}`);
      delete r.parts[part];
      this.#keep(r);
    }
    return this.#end(r);
  }
  async #ask(call, body, who) {
    if (this.now() < this.#until) return {};      // the ERP named a time to wait
    let said = null;
    try { said = await this.post(call, body, who); } catch { /* no answer */ }
    if (!said || typeof said !== 'object') return {};
    if (said.code === 'too_many' && Number.isInteger(said.wait_s) && said.wait_s > 0) this.#until = this.now() + Math.min(said.wait_s, 86400) * 1000;
    return said;
  }
}

module.exports = { Reports, parse, words, drawGrey, newest, PICTURE, SIDE };
