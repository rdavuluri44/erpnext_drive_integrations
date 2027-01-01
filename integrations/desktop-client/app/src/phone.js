// Signing in with two characters from the phone (P422): what stands on the sign-in page in the place of the passkey question, and the browser's own
// part at the sign-in service. The node (phone.go) hears the phone and talks to the business system. While the way is off, or nobody says that it is
// on, nothing here shows or changes anything. An error of any kind signs nobody in and leaves a page that one can go on from. The characters, the
// number, the note and F go to the node and into the body of one request, and nowhere else: never into an address, the log or a report.
// Written with AI assistance (Claude).
'use strict';

const KEPT = 15 * 60000;          // the node's word counts so long
const WAIT = 3000;                // a passkey question waits so long for the first word
const FRESH = 4 * 60000;          // an older question may have run out at the sign-in service: the page is loaded again for a new one
const AFTER = 2500;               // after a passkey window closed: the page may be on its way
const ANSWER = 10000;             // for one request
const WHO = 5000;                 // for the question who is signed in, after an answer that was lost
const FLOW = '/api/v3/flows/executor/computer-signin/', ME = '/api/v3/core/users/me/';
const { CLIENT_COOKIE } = require('./core.js');
const CHARACTERS = /^[2-9A-HJKMNP-Z]{2}$/, STAGE = 'ak-stage-prompt';

const readJson = text => { try { const j = JSON.parse(text); return j && typeof j === 'object' ? j : {}; } catch { return {}; } };
// F, the number of this browser's own flow, from the sign-in service's first step; '' when it is any other step.
function browserOf(status, text) {
  const j = readJson(text), fields = Array.isArray(j.fields) ? j.fields : [], named = name => fields.find(f => f && f.field_key === name);
  const f = named('browser');
  return status === 200 && j.component === STAGE && f && named('note') && named('number') && /^[0-9a-f]{32}$/.test(f.initial_value) ? f.initial_value : '';
}
const signedIn = (status, text) => status === 200 && readJson(text).component === 'xak-flow-redirect';
// Any other step of the service is a clear no. What is no step at all says nothing: the browser may be signed in.
const unclear = (status, text) => status !== 200 || typeof readJson(text).component !== 'string';
const somebody = (status, text) => { const u = readJson(text).user; return status === 200 && !!u && typeof u.username === 'string' && u.username !== ''; };

// What it needs: config; now(); send(message) to the node; log(text); session() for the requests; refresh() draws; pass() lets the page's own passkey
// question go; reload() the sign-in page; done() goes on to the Desk; near() nobody is signed in, or the sign-in page is about to come; there() that page is
// in front and can be used; passkeys() how many passkey questions are open.
class Phone {
  #way = { on: false, known: false, at: -Infinity }; #at = ''; #passes = false; #late = null; #after = null;
  constructor(it) { Object.assign(this, { page: null, window: null, text: '', hears: false, quiet: false }, it); }

  get way() { return !this.#way.known || this.now() - this.#way.at >= KEPT ? '' : this.#way.on ? 'on' : 'off'; }
  get able() { return !!this.config.hasNode && !!this.config.sign_in_site && this.config.sign_in_site !== this.config.deskOrigin; }

  // ---- the page ----------------------------------------------------------------------------------------------------------

  // A page of the sign-in service begins: does its passkey question wait for us? Asked before any script of it runs.
  holds() {
    const passes = this.#passes;
    this.#passes = false;
    return this.able && !passes && this.way !== 'off';
  }
  // Another page stands there, whichever.
  moved() {
    this.#stop();
    if (this.window && !this.window.typed) this.window = null;
    this.page = null;
    this.text = '';
    this.look();
  }
  // The page asks for a passkey, and we hold that.
  asked() {
    if (!this.able) return this.pass();
    this.page ??= { since: this.now(), shown: false, used: false };
    if (this.page.shown) return;
    if (this.way === 'on') return this.#show();
    if (this.way === 'off') return this.#off();
    this.look();
    clearTimeout(this.#late);
    this.#late = setTimeout(() => { if (this.page && !this.page.shown) this.#off(); }, WAIT);
  }
  #off() { this.#stop(); this.page = null; this.pass(); this.look(); }      // exactly today's page
  #show() { this.#stop(); this.page.shown = true; this.look(); this.refresh(); }
  #stop() { clearTimeout(this.#late); clearTimeout(this.#after); }
  // The page's own passkey window has closed without a sign-in: ours stands there again. Its question is used up.
  passkeyEnded() {
    const page = this.page;
    if (!page || page.shown || !page.used) return;
    clearTimeout(this.#after);
    this.#after = setTimeout(() => { if (this.page === page && !this.passkeys()) this.#show(); }, AFTER);
  }

  get shows() { return !!this.page && this.page.shown; }
  get types() { return this.shows && !!this.window; }      // the field is there and takes the keyboard
  // hears: without it the line is left out, for nobody would hear the phone; "Show QR" stays.
  get state() {
    const w = this.window;
    return w ? { code: w.typed ? 'busy' : 'type', hears: true, id: w.id, left: Math.max(0, Math.round((w.until - this.now()) / 100) / 10) } : { code: this.text || 'rest', hears: this.hears, quiet: this.quiet };
  }

  // ---- what the person does ----------------------------------------------------------------------------------------------

  // "Show QR": exactly today's passkey step.
  qr() {
    const page = this.page;
    if (!this.shows || (this.window && this.window.typed)) return;
    this.window = null;
    this.text = '';
    if (page.used || this.now() - page.since > FRESH) { this.page = null; this.#passes = true; this.reload(); }
    else { page.shown = false; page.used = true; this.pass(); }
    this.look();
    this.refresh();
  }
  // After several starts that nobody used, this PC opens no field for a while (the node counts). Only then the line can be pressed, and that ends it.
  press() { if (this.shows && this.quiet && !this.window) this.send({ t: 'phone_press' }); }

  async typed(text) {
    const w = this.window;
    if (!this.shows || !w || w.typed || this.now() >= w.until || !CHARACTERS.test(text)) return;
    w.typed = true;
    this.send({ t: 'phone_typing', id: w.id });      // the characters follow with F: until then this start must not count as unused
    this.page.used = true;      // the sign-in service knows one flow for each browser: the page's own question ends with ours
    this.refresh();
    const f = await this.#ask('GET').then(r => browserOf(...r), () => '');
    if (this.window !== w) return;
    w.browser = f;
    // Nobody is signed in here, by the service's own word: only then "somebody is" can mean this sign-in, should its answer be lost.
    if (f) w.nobody = this.#ask('GET', null, ME, WHO).then(([status]) => status === 401 || status === 403, () => false);
    this.send({ t: 'phone_typed', id: w.id, characters: text, browser: f });      // without F the node ends it and says so
  }

  // ---- what the node says ------------------------------------------------------------------------------------------------

  said(line) {
    const w = this.window, ours = !!w && w.id === line.id;
    switch (line.t) {
      case 'phone_way':
        this.#way = { on: line.on, known: line.known, at: this.now() };
        if (this.page && !this.page.shown && !this.page.used) { if (this.way === 'on') this.#show(); else this.#off(); }
        break;
      case 'phone_quiet': if (this.quiet !== line.on) { this.quiet = line.on; this.refresh(); } break;
      case 'phone_hears': if (!this.hears) { this.hears = true; this.log('phone: listening'); this.refresh(); } break;
      case 'phone_deaf': if (this.hears || this.deaf !== line.why) { this.hears = false; this.deaf = line.why; this.log('phone: not listening, ' + line.why); this.refresh(); } break;
      case 'phone_window':
        if (!this.shows || (w && w.typed)) return;
        this.window = { id: line.id, until: this.now() + line.seconds * 1000, typed: false, browser: '', noted: false };
        this.text = '';
        this.refresh();
        break;
      case 'phone_closed':      // who typed, but too late or beside another PC, hears that it did not work
        if (ours && w.typed) this.#fails('failed'); else if (ours) { this.window = null; this.refresh(); }
        break;
      case 'phone_refused':      // after the note it means that the time is over: the business system ends that sign-in, whatever still comes
        if (ours && w.noted) w.over = true; else if (ours) this.#fails(line.why === 'wrong_code' ? 'wrong' : 'failed');
        break;
      case 'phone_note': if (ours && w.typed && w.browser && !w.noted) this.#signIn(w, line); break;
    }
  }
  // The node has gone, and this start with it.
  lost() {
    this.#at = '';
    this.hears = this.quiet = false;
    const w = this.window;
    if (w && w.noted) w.over = true;      // nobody can tell the business system that it went well: it ends that sign-in
    else if (w && w.typed) this.#fails('failed'); else if (w) this.window = null;
  }

  async #signIn(w, { note, number }) {
    w.noted = true;
    const nobody = await w.nobody;
    // null: no answer, or none that says anything. Then the service is asked once who is signed in here.
    let ok = await this.#ask('POST', { component: STAGE, browser: w.browser, note, number }).then(r => signedIn(...r) || (unclear(...r) ? null : false), () => null);
    const lost = ok === null;
    if (lost) ok = nobody && await this.#ask('GET', null, ME, WHO).then(r => somebody(...r), () => false);
    // "Not signed in" never stands before a login: what this browser holds of one goes first.
    if (w.over || (lost && !ok)) { await this.#forget(); ok = false; }
    this.send({ t: 'phone_end', id: w.id, end: ok ? 'signed_in' : 'failed' });
    if (this.window !== w) return;
    if (!ok) return this.#fails('failed');
    this.log('phone: signed in');
    this.window = this.page = null;
    this.look();
    this.refresh();
    this.done();
  }
  #fails(text) {
    this.log('phone: not signed in');
    this.window = null;
    this.text = text;
    this.refresh();
  }

  // One request to the flow, as this browser: with its cookies and through its own way out. The engine's errors may name what was sent: nobody gets them.
  async #ask(method, body, path = FLOW, wait = ANSWER) {
    const site = this.config.sign_in_site, session = this.session(), csrf = (await session.cookies.get({ url: site, name: 'authentik_csrf' }))[0];
    const headers = { accept: 'application/json', origin: site, ...(body && { 'content-type': 'application/json' }), ...(csrf && { 'x-authentik-csrf': csrf.value }) };
    const r = await session.fetch(site + path, { method, headers, credentials: 'include', redirect: 'error', cache: 'no-store', signal: AbortSignal.timeout(wait), ...(body && { body: JSON.stringify(body) }) });
    return [r.status, (await r.text()).slice(0, 256 * 1024)];
  }

  // The sign-in service's own cookies of this window. Ours stays: it only says which program asks, and the next try needs it.
  async #forget() {
    const { cookies } = this.session(), host = new URL(this.config.sign_in_site).hostname;
    for (const c of await cookies.get({ domain: host }).catch(() => [])) if (c.name !== CLIENT_COOKIE) await cookies.remove(`https://${host}${c.path || '/'}`, c.name).catch(() => {});
  }

  // ---- where the person is -----------------------------------------------------------------------------------------------

  // The node asks whether the way is on, and listens, only as far as this says.
  look() {
    if (!this.able) return;
    const at = !this.near() ? '' : this.shows && (this.there() || (this.window && this.window.typed)) ? 'held' : 'page';
    if (at === this.#at) return;
    this.#at = at;
    if (at !== 'held' && this.window && !this.window.typed) this.window = null;
    this.send({ t: 'phone', at });
  }
}

module.exports = { Phone, browserOf, signedIn, KEPT, WAIT, FRESH, AFTER };
