// What went wrong on this PC goes to the ERP by itself (its module fault_logs; CONTRACT.md 23): the kind, the part, the time, the memory and
// what our own log said in the ten minutes before, as fixed codes. Never a line of the log, so nothing that was typed, no name, title,
// address or key can be in it. All of it runs here in the main process: a page that hangs or is gone changes nothing.
// Written with AI assistance (Claude).
'use strict';
const crypto = require('node:crypto');
const fs = require('node:fs');
const https = require('node:https');
const os = require('node:os');
const path = require('node:path');

const CALL = '/api/method/erpnext_drive_integrations.fault_logs.api.report';
const MINUTE = 60000, BEFORE = 10 * MINUTE, HOUR = 60 * MINUTE, WEEK = 7 * 24 * HOUR;
const EVENTS = 200, KEPT = 20, AGAIN = 10 * MINUTE, SIZE = 32 * 1024;
// Reports an hour and a day, for each class by itself, as the ERP counts them: a website that hangs all day keeps no frozen screen away.
const ALLOWED = { serious: [6, 30], other: [6, 30], website: [2, 6] };
const SERIOUS = new Set(['screen_frozen', 'program_crashed', 'start_failed', 'sign_in_failed', 'update_failed']), ORDER = ['serious', 'other', 'website'];
const classOf = r => (SERIOUS.has(r.kind) ? 'serious' : r.part === 'browser' ? 'website' : 'other');
const TRIES = [1, 5, 15, 60].map(n => n * MINUTE);
const BEAT = 5000, STOOD = 30000, ASLEEP = 10 * MINUTE;      // the main process stood still for so long; longer than ASLEEP was a sleep
const DROPS = 5, DROPS_IN = 30 * MINUTE;
const DONE = new Set(['bad_request', 'too_big', 'too_old', 'off']);      // the ERP will never take this one

// Our log's lines as codes, the first that fits. What is not here goes as "other": a new line of the log needs its row only to be told apart.
const CODES = [
  [/^start: refused/, 'program_error'], [/^start: /, 'program_started'], [/^(end$|window: ends)/, 'program_ended'], [/^engine: did not start/, 'program_error'], [/^program: /, 'program_error'],
  [/^page: slow to answer/, 'page_slow'], [/^page: answers again/, 'page_answers'], [/^page: (its process ended|ended)/, 'page_crashed'], [/^(web: a page|rights: its page) ended by itself/, 'page_crashed'],
  [/^page: did not load, (-?\d{1,6})/, 'page_not_loaded'], [/^page: the sign-in failed, (\d{1,3})/, 'sign_in_failed'], [/^page: certificate refused/, 'certificate_refused'], [/^page: ([a-z-]+|the person loads the Desk again)$/, 'page_loaded'],
  [/^(site: (a page load was refused|blocked)|web: an address was refused|web: that site is|rights: another address)/, 'page_refused'],
  [/^(download: given to the Desk|web: a file (for the Desk|was given))/, 'file_downloaded'], [/^(download: (did not finish|not begun|stopped)|web: a file (did not|could not))/, 'file_failed'],
  [/^(download: blocked|(web|rights): an? (upload|download) was refused)/, 'file_refused'],
  [/^node: connected/, 'private_network_back'], [/^node: (lost|failed)/, 'private_network_lost'], [/^node: (ended by itself|did not start)/, 'node_ended'],
  [/^rights: opened/, 'rights_opened'], [/^rights: closed/, 'rights_closed'],
  [/^sign-out: what our sites kept is wiped/, 'signed_out'], [/^sign-in: somebody is in/, 'signed_in'],
  [/^window: the PC goes to sleep/, 'slept'], [/^window: the PC woke/, 'woke'], [/^window: locked/, 'screen_locked'], [/^window: put away/, 'window_hidden'], [/^window: in front/, 'window_shown'],
  [/^support: a view began/, 'support_started'], [/^support: a view ended/, 'support_ended'], [/^calls: one began/, 'call_started'], [/^calls: it ended/, 'call_ended'],
  [/^window: the screens changed/, 'display_changed'], [/^graphics: ended by itself, (\d{1,10})/, 'graphics_crashed'], [/^helper: ended by itself, (\d{1,10})/, 'helper_crashed'],
  [/^update: did not work/, 'update_failed'], [/^update: looked, /, 'update_checked'], [/^update: installs/, 'update_started'], [/^update: the pause/, 'update_paused'],
];
function eventOf(text) {
  for (const [form, e] of CODES) { const m = form.exec(text); if (m) { const n = /^-?\d+$/.test(m[1] || '') ? Math.min(Math.abs(Number(m[1])), 2 ** 31 - 1) : null; return n === null ? { e } : { e, n }; } }
  return { e: 'other' };
}

// The last lines of the log of a run that ended without a word: [{at, e, n}], and nothing after the newest of them.
const LINE = /^(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d) (.*)$/;
function eventsOf(log) {
  const all = String(log || '').split(/\r?\n/).slice(-1000).map(l => LINE.exec(l)).filter(Boolean).map(m => ({ at: new Date(m[1], m[2] - 1, m[3], m[4], m[5], m[6]).getTime(), ...eventOf(m[7]) }));
  const last = all.length ? all[all.length - 1].at : 0;
  return all.filter(x => x.at <= last && last - x.at <= BEFORE).slice(-EVENTS);
}

// What the ERP takes (fault_logs/rules.py). A report that comes back from the disk is made again of these and of numbers, whatever stood in the file.
const KINDS = new Set(['screen_frozen', 'page_hung', 'page_crashed', 'program_crashed', 'graphics_crashed', 'helper_crashed', 'out_of_memory', 'start_failed', 'sign_in_failed', 'update_failed', 'network_drops', 'box_waits']);
const PARTS = new Set(['screen', 'desk', 'editor', 'drive', 'mail', 'chat', 'documents', 'browser', 'rights', 'sign_in', 'start', 'update', 'network', 'node', 'graphics', 'program', 'unknown']);
const NAMES = new Set([...CODES.map(c => c[1]), 'other']), VERSION = /^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$/;
function again(r) {
  if (!r || typeof r.id !== 'string' || !/^[0-9a-f]{32}$/.test(r.id) || !Number.isFinite(r.at) || Math.abs(r.at) > 8e15 || !KINDS.has(r.kind) || !PARTS.has(r.part) || typeof r.version !== 'string' || !VERSION.test(r.version)) return null;
  const made = { v: 1, id: r.id, client: 'windows', name: 'windows', version: r.version, at: r.at, kind: r.kind, part: r.part, mode: r.mode === 'work' ? 'work' : 'none', again: whole(r.again, 9999), up_s: whole(r.up_s, 366 * 86400),
    log: (Array.isArray(r.log) ? r.log : []).filter(x => x && NAMES.has(x.e)).slice(-EVENTS).map(x => ({ s: whole(x.s, 600), e: x.e, ...(Number.isFinite(x.n) ? { n: whole(x.n, 2 ** 31 - 1) } : {}) })) };
  const mem = r.mem && typeof r.mem === 'object' ? ['total_mb', 'free_mb', 'app_mb'].filter(k => Number.isFinite(r.mem[k])).map(k => [k, whole(r.mem[k], 2 ** 31 - 1)]) : [];
  if (mem.length) made.mem = Object.fromEntries(mem);
  return made;
}

const stamp = ms => new Date(ms).toISOString().slice(0, 19) + 'Z';
const sha256 = text => crypto.createHash('sha256').update(text, 'utf8').digest('hex');
const whole = (n, most) => Math.max(0, Math.min(most, Math.round(Number(n) || 0)));

// Directly to the ERP, with Node's own connection: the engine and its network process may be what failed. Gives [status, code or '']; 0 without an answer.
function post(origin, body, done) {
  let over = false;
  const end = (status, code) => { if (!over) { over = true; done(status, code); } };
  try {
    const raw = Buffer.from(body), ask = https.request(origin + CALL, { method: 'POST', timeout: 20000, agent: false, headers: { 'Content-Type': 'application/json', 'Content-Length': raw.length } }, answer => {
      let said = '';
      answer.setEncoding('utf8');
      answer.on('data', d => { said += d; if (said.length > 8192) { end(0, ''); ask.destroy(); } });
      answer.on('error', () => end(0, ''));
      answer.on('end', () => { let m = null; try { m = JSON.parse(said).message; } catch { /* no answer of ours */ } end(answer.statusCode, m && m.ok === true ? 'ok' : m && typeof m.code === 'string' ? m.code : ''); });
    });
    ask.on('timeout', () => ask.destroy());
    ask.on('error', () => end(0, ''));
    ask.on('close', () => end(0, ''));
    ask.end(raw);
  } catch { end(0, ''); }
}

class Faults {
  #events = []; #queue = []; #sent = []; #drops = []; #last = new Map(); #tries = 0; #timer = null; #busy = false; #beatAt = 0; #beat = null; #woke = -Infinity; #held = 0; #held_back = new Map(); #offer = ''; #base = 0; #late = null;
  // {data, version, origin ('' without a server), now, up, write(file, text) -> whether, read(file), post, memory() -> {total_mb, free_mb, app_mb}, sign(sha) -> Promise of {signature, machine_key} or null, mode() -> 'work' or 'none', boxed() -> whether a box of Windows is open over the window}
  constructor(start) {
    Object.assign(this, { post, sign: async () => null, mode: () => 'none', boxed: () => false, memory: () => ({ total_mb: whole(os.totalmem() / 2 ** 20, 2 ** 31 - 1), free_mb: whole(os.freemem() / 2 ** 20, 2 ** 31 - 1) }) }, start);
    this.file = path.join(this.data, 'faults.json');
    this.mark = path.join(this.data, 'running');
    this.began = this.up();
    this.ending = false;
    this.#base = this.now() - this.up();
    try {
      const kept = JSON.parse(this.read(this.file, 1 << 20) || '{}');
      if (Array.isArray(kept.queue)) this.#queue = kept.queue.map(again).filter(Boolean).slice(-KEPT);
      if (Array.isArray(kept.sent)) this.#sent = kept.sent.filter(x => Array.isArray(x) && ALLOWED[x[0]] && Number.isFinite(x[1]));
      if (typeof kept.offer === 'string') this.#offer = kept.offer;
    } catch { /* damaged: nothing waits */ }
  }

  // The PC's clock was set (right, mostly): what we noted by the old one moves along, so a report is not taken for a week old and dropped, or sent with a wrong time.
  #clock() {
    const base = this.now() - this.up(), by = base - this.#base;
    this.#base = base;
    if (Math.abs(by) <= MINUTE) return;
    for (const x of [...this.#events, ...this.#queue, ...this.#last.values()]) x.at += by;
    for (const x of this.#sent) x[1] += by;
    this.#drops = this.#drops.map(t => t + by);
    for (const [id, t] of this.#held_back) this.#held_back.set(id, t + by);
    if (this.#queue.length || this.#sent.length) this.#keep();
  }

  // ---- what our log says

  line(text) {
    this.#clock();
    const at = this.now();
    this.#events.push({ at, ...eventOf(String(text)) });
    while (this.#events.length > EVENTS || (this.#events.length && at - this.#events[0].at > BEFORE)) this.#events.shift();
  }

  // ---- what went wrong

  happened(kind, part, { at = this.now(), events = this.#events, memory = true, version = this.version, up = this.up() - this.began, mode = this.mode() } = {}) {
    if (this.ending || !this.origin) return;
    this.#clock();
    const key = `${kind} ${part}`, last = this.#last.get(key);
    if (last && at - last.at >= 0 && at - last.at < AGAIN) {      // the same once more: a count, no second report
      const waits = this.#queue.find(r => r.id === last.id);
      if (waits) { waits.again = Math.min(9999, waits.again + 1); this.#keepSoon(); } else last.again++;
      return;
    }
    const report = { v: 1, id: crypto.randomBytes(16).toString('hex'), client: 'windows', name: 'windows', version, at, kind, part, mode, again: last ? last.again : 0, up_s: whole(up / 1000, 366 * 86400),
      log: events.filter(x => at - x.at <= BEFORE).slice(-EVENTS).map(x => ({ s: whole((at - x.at) / 1000, 600), e: x.e, ...(x.n === undefined ? {} : { n: x.n }) })) };
    if (memory) report.mem = this.memory();
    this.#last.set(key, { at, id: report.id, again: 0 });
    this.#queue.push(report);
    // Too many wait: the oldest of the least serious class goes.
    if (this.#queue.length > KEPT) { const least = ORDER.findLast(c => this.#queue.some(r => classOf(r) === c)); this.#queue.splice(this.#queue.findIndex(r => classOf(r) === least), 1); }
    this.#keep();
    this.soon();
  }
  // A fault that comes again and again is written once a minute, not each time.
  #keepSoon() { this.#late ??= setTimeout(() => this.#keep(), MINUTE); if (this.#late.unref) this.#late.unref(); }
  #keep() { clearTimeout(this.#late); this.#late = null; this.write(this.file, JSON.stringify({ queue: this.#queue, sent: this.#sent, offer: this.#offer })); }      // a full disk: it is sent all the same, or lost
  get waiting() { return this.#queue.length; }

  // The page and process events of the engine, from one place for all of them. part: of the app; '' when it closes this page itself.
  // A page behind an open box (print, a file window, a message) cannot answer: no hang.
  slow(part) { if (part && !this.boxed()) this.happened('page_hung', part); }
  gone(part, reason) { if (part && reason !== 'clean-exit') this.happened(reason === 'oom' ? 'out_of_memory' : 'page_crashed', part); }
  helper(type, reason) { if (reason !== 'clean-exit') this.happened(type === 'GPU' ? 'graphics_crashed' : 'helper_crashed', type === 'GPU' ? 'graphics' : 'program'); }
  // The private network was there and is not any more.
  dropped() {
    this.#clock();
    const at = this.now();
    this.#drops = [...this.#drops.filter(t => at - t < DROPS_IN), at];
    if (this.#drops.length >= DROPS) { this.#drops = []; this.happened('network_drops', 'network'); }
  }
  // The updater's word on its last try: the version it offered did not come up. Said once for each version.
  updater(text) {
    let s = null;
    try { s = JSON.parse(text || ''); } catch { return; }
    if (!s || s.reason !== 'version_failed' || typeof s.offered !== 'string' || !/^[0-9.]{1,40}$/.test(s.offered)) return;
    this.update(s.offered);
  }
  // An update did not work: once for each version, also after a restart. Without a version (none could be had) as every other fault.
  update(version) {
    if (version && version === this.#offer) return;
    this.#offer = version || this.#offer;
    this.happened('update_failed', 'update');
    this.#keep();
  }

  // ---- a run that ended without a word, and a main process that stood still

  // Before anything else of this start: was the last run ended by itself? A PC that was switched off or restarted in between says nothing.
  starts(log) {
    const boot = this.now() - this.up(), text = this.read(this.mark, 4096);
    let last = null;
    try { last = JSON.parse(text || ''); } catch { /* none, or damaged */ }
    this.write(this.mark, JSON.stringify({ boot, version: this.version, up: false }));
    if (!last || !Number.isFinite(last.boot) || Math.abs(last.boot - boot) > 5 * MINUTE || !VERSION.test(last.version)) return;
    const events = eventsOf(log), at = events.length ? Math.min(events[events.length - 1].at, this.now()) : this.now();
    if (last.up) this.happened('program_crashed', 'program', { at, events, memory: false, version: last.version, up: 0, mode: 'none' });
    else this.happened('start_failed', 'start', { at, events, memory: false, version: last.version, up: 0, mode: 'none' });
  }
  isUp() {
    this.write(this.mark, JSON.stringify({ boot: this.now() - this.up(), version: this.version, up: true }));
    this.#beatAt = this.up();
    this.#beat = setInterval(() => this.beat(), BEAT);
  }
  // Windows' own box waits for an answer in our main process: that is no hang.
  holds(run) { this.#held++; try { return run(); } finally { this.#held--; this.#beatAt = this.up(); } }
  woke() { this.#woke = this.up(); }
  beat() {
    const now = this.up(), stood = now - this.#beatAt - BEAT;
    this.#beatAt = now;
    if (stood < STOOD || stood > ASLEEP || this.#held) return;
    // Windows may say only a moment later that the PC slept.
    setTimeout(() => { if (Math.abs(this.#woke - now) > MINUTE) this.happened('screen_frozen', 'screen'); }, 3000);
  }
  // Ended as it should, or it says itself why not.
  ends() { if (this.#late) this.#keep(); this.ending = true; clearInterval(this.#beat); clearTimeout(this.#timer); try { fs.rmSync(this.mark, { force: true }); } catch { /* then the next start tells of an end that was none */ } }

  // ---- sending

  // Something changed for the better (the private network is there, the PC was approved): try at once.
  soon() { this.#tries = 0; this.#plan(0); }
  // When this class may send again, by our own count.
  #free(of, now) {
    const mine = this.#sent.filter(x => x[0] === of).map(x => x[1]), hour = mine.filter(t => now - t < HOUR), [anHour, aDay] = ALLOWED[of];
    return Math.max(now, hour.length >= anHour ? hour[hour.length - anHour] + HOUR : 0, mine.length >= aDay ? mine[mine.length - aDay] + 24 * HOUR : 0);
  }
  #plan(ms) { clearTimeout(this.#timer); if (this.#queue.length && !this.ending) { this.#timer = setTimeout(() => this.send(), ms); if (this.#timer.unref) this.#timer.unref(); } }

  async send() {
    if (this.#busy || this.ending) return;
    this.#busy = true;
    let wait = 0;
    try { wait = await this.#one(); } catch { wait = this.#later(); }      // a fault of the reporting itself is never reported
    this.#busy = false;
    this.#plan(wait);
  }
  #later() { return TRIES[Math.min(this.#tries++, TRIES.length - 1)]; }
  async #one() {
    this.#clock();
    const now = this.now(), fresh = r => now - r.at <= WEEK, kept = this.#queue.filter(fresh);
    if (kept.length !== this.#queue.length) { this.#queue = kept; this.#keep(); }
    if (!this.#queue.length) return 0;
    this.#sent = this.#sent.filter(([, t]) => now - t >= 0 && now - t < 24 * HOUR);
    // The most serious first, then the oldest; one that the ERP refused for now, or whose class has used its allowance, lets the others pass.
    const when = r => Math.max(this.#free(classOf(r), now), this.#held_back.get(r.id) || 0);
    const report = ORDER.flatMap(c => this.#queue.filter(r => classOf(r) === c)).find(r => when(r) <= now);
    if (!report) return Math.max(1000, Math.min(...this.#queue.map(when)) - now);
    // Which PC we are, the node says with its answer; the first one is for nothing else.
    this.machine ??= ((await this.sign(sha256(''))) || {}).machine_key;
    if (!this.machine) return this.#later();
    let text = '';
    for (const out = { ...report, machine_key: this.machine, at: stamp(Math.min(report.at, now)), now: stamp(now) }; ;) {
      text = JSON.stringify(out);
      if (Buffer.byteLength(text) <= SIZE || !out.log.length) break;
      out.log = out.log.slice(Math.ceil(out.log.length / 4));
    }
    const signed = await this.sign(sha256(text));
    if (!signed || !signed.signature) return this.#later();
    const [status, code] = await new Promise(done => this.post(this.origin, JSON.stringify({ report: text, signature: signed.signature }), (...said) => done(said)));
    if ((status === 200 && code === 'ok') || DONE.has(code)) {
      this.#queue = this.#queue.filter(r => r.id !== report.id);
      if (status === 200) this.#sent.push([classOf(report), now]);
      this.#tries = 0;
      this.#keep();
      return 0;
    }
    if (status === 429) { this.#held_back.set(report.id, now + HOUR); return 0; }      // this one waits an hour; the next may go
    if (code === 'not_known') { this.machine = undefined; return HOUR; }      // not approved any more, or not yet
    return this.#later();
  }
}

// The frames of a page by their process: [{id, pid, main (the page's own frame is in it), part, frames (the first is the one to ask)}]. Several frames can share one;
// the most telling gives the name: the editor, else Chat, else the page itself. An address is only looked at. A frame that goes while we look is left out.
function processes(frames, { part, chat, alive }) {
  const found = new Map(), RANK = { editor: 2, chat: 1 };
  frames.forEach((f, at) => {
    try {
      const id = f.processId, pid = f.osProcessId;
      if ((at && f.visibilityState === 'hidden') || !alive(pid)) return;
      const own = !at || part !== 'desk' ? part : /\/web-apps\/apps\//.test(f.url) ? 'editor' : chat && f.origin === chat ? 'chat' : part;
      const p = found.get(id) || { id, pid, main: false, part: own, frames: [] };
      if ((RANK[own] || 0) > (RANK[p.part] || 0)) p.part = own;
      p.main ||= !at;
      p.frames.push(f);
      found.set(id, p);
    } catch { /* it has just gone */ }
  });
  return [...found.values()];
}
// Whether one of `ours`, whose process has ended, still stands in the page like that. Electron goes on listing such a frame, as the same object, and throws at every
// question to it. A frame that went elsewhere has a process that runs, one that was closed is not listed.
const stands = (frames, ours, alive) => frames.some(f => { if (!ours.includes(f)) return false; try { return !alive(f.osProcessId); } catch { return true; } });

// Whether the pages in front still answer. The engine says it of no page that its developer interface is attached to (files.js: the Desk, the websites, full
// rights), so the main process asks itself: every 5 seconds the smallest question, one for each process of a page in front. Nothing that is hidden is asked.
// A page behind an open box of Windows (a message, print, a file picker) cannot answer and is not hung; our window takes no click then. When somebody clicks in
// it all the same after 5 minutes, the box may be out of sight, and that is told as a fault of its own.
class Hangs {
  static EVERY = 5000; static HUNG = 15000; static BOX = 5 * MINUTE;
  #pages = new Map(); #ticked = -Infinity; #box = null; #boxTold = false;
  // pages() -> [{key, part, ask() -> Promise, ended() -> whether its process has ended while it still stands in the page}]; ended(part); boxed() -> whether a box is open; hung(part), back(), box(open), waits(part)
  constructor(app) { this.app = app; }
  tick(now) {
    if (now - this.#ticked < Hangs.EVERY) {      // an end is seen at once: the keyboard may have been there
      for (const [key, mine] of this.#pages) if (mine.ended()) { this.#pages.delete(key); this.app.ended(mine.part); }
      return;
    }
    const stood = now - this.#ticked > 3 * Hangs.EVERY, boxed = this.app.boxed();      // the PC slept, or this program itself stood still
    this.#ticked = now;
    if (boxed !== (this.#box !== null)) { this.#box = boxed ? now : null; this.#boxTold = false; this.app.box(boxed); }
    const there = new Map(this.app.pages().map(p => [p.key, p]));
    for (const [key, mine] of this.#pages) {
      const ended = mine.ended();
      if (ended) this.app.ended(mine.part);
      if (ended || !there.has(key)) { this.#pages.delete(key); there.delete(key); }
    }
    for (const [key, page] of there) {
      let mine = this.#pages.get(key);
      if (!mine) this.#pages.set(key, mine = { waits: false, from: now, asked: -Infinity, told: false });
      Object.assign(mine, { part: page.part, ended: page.ended });
      if (!mine.waits || stood || boxed) mine.from = now;
      if (mine.waits && !mine.told && now - mine.from >= Hangs.HUNG) { mine.told = true; this.app.hung(mine.part); }
      if (mine.told && now - mine.asked < MINUTE) continue;      // it hangs: its questions would only pile up
      mine.waits = true;
      mine.asked = now;
      const answered = () => { if (this.#pages.get(key) !== mine) return; mine.waits = false; if (mine.told) { mine.told = false; this.app.back(); } };
      Promise.resolve().then(page.ask).then(answered, answered);      // a no is an answer too: that document has gone
    }
  }
  // Somebody clicked in our window while a box is open.
  clicked(now) {
    if (this.#box === null || this.#boxTold || now - this.#box < Hangs.BOX) return;
    const page = [...this.#pages.values()].find(p => p.waits);
    if (page) { this.#boxTold = true; this.app.waits(page.part); }
  }
}

module.exports = { Faults, Hangs, processes, stands, eventOf, eventsOf, KINDS, PARTS, CODES };
