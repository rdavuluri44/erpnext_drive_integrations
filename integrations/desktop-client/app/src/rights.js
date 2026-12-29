// Full rights in the sign-in service, inside our one window (CONTRACT.md 22): the place of an outside website, with a strip of our own above it. Its session is
// in memory and new each time, so the Desk's sign-in there is another one and stays as it is. It goes to the sign-in service's address and nowhere else, and
// that address comes from our settings, never from a page. When it ends is said by the Desk, by the time (core.RightsTime) and by every sign-out.
'use strict';
const path = require('node:path');
const { WebContentsView, session } = require('electron');
const { originOf, clientCookie, RightsTime, RIGHTS_START } = require('./core.js');
const { isFileAnswer, carried, LOCKS, SANDBOX } = require('./web.js');
const { Files } = require('./files.js');

const ANSWER_FOR = 20000;      // milliseconds the Desk has to end them at the server; then the space goes all the same

// app: {config, log, now(), tell(event), layout(), changed(), removeView(view), onKey(wc, e, input), ground(), proxy(session), dropFolder}
class Rights {
  #number = 0; #old = new Set(); #late = null; #done = null;
  case = ''; view = null; session = null; time = null; shown = false; ending = false;
  constructor(app) { this.app = app; }

  get able() { return !!this.app.config.sign_in_site && this.app.config.sign_in_site !== this.app.config.deskOrigin; }
  has(wc) { return !!wc && !!this.view && this.view.webContents === wc; }
  get front() { return this.shown ? this.view : null; }
  get state() { const left = this.time ? this.time.left(this.app.now()) : null; return { code: this.ending ? 'working' : left === null ? '' : 'time', left: left === null ? '' : `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` }; }

  // Returns '' or why not.
  open(id) {
    if (!this.able) return 'not_here';
    if (this.case === id) { this.show(true); return ''; }
    this.close();
    Object.assign(this, { case: id, shown: true, ending: false, time: new RightsTime(this.app.now()) });
    const s = this.session = this.#fresh(), view = this.view = this.#area(s), { webContents: wc } = view;
    Promise.all([this.app.proxy(s), s.cookies.set(clientCookie(this.app.config)), wc.files.start(true)])
      .then(() => { if (this.view === view && !wc.isDestroyed()) wc.loadURL(this.app.config.sign_in_site + RIGHTS_START).catch(() => {}); }, () => { if (this.view === view) { this.app.log('rights: the space could not be made'); this.lost(); } });
    this.app.log('rights: opened');
    this.app.changed();
    return '';
  }

  // Memory only, and only the sign-in service: no other address for a page, a picture or a call.
  #fresh() {
    const s = session.fromPartition('wc-rights-' + ++this.#number, { cache: false }), { config, log } = this.app;
    const ours = address => originOf(address.replace(/^wss:/i, 'https:')) === config.sign_in_site;
    s.setSpellCheckerEnabled(false);
    s.setDownloadPath(this.app.dropFolder);
    for (const f of ['preload-common.js', 'preload-web.js']) s.registerPreloadScript({ type: 'frame', filePath: path.join(__dirname, f) });
    s.webRequest.onBeforeRequest((d, answer) => {
      const page = d.resourceType === 'mainFrame' || d.resourceType === 'subFrame';
      if (/^(?:devtools|about):/i.test(d.url) || (!page && /^(?:data|blob):/i.test(d.url))) return answer({});
      if (!ours(d.url)) { if (page) log('rights: another address was refused'); return answer({ cancel: true }); }
      if (d.uploadData && carried(d.uploadData) === 'file') { log('rights: an upload was refused'); return answer({ cancel: true }); }
      answer({});
    });
    s.webRequest.onBeforeSendHeaders((d, answer) => answer({ cancel: Object.keys(d.requestHeaders).some(k => k.toLowerCase() === 'service-worker') }));
    s.webRequest.onHeadersReceived((d, answer) => {
      if (d.resourceType !== 'mainFrame' && d.resourceType !== 'subFrame') return answer({});
      const headers = { ...d.responseHeaders };
      if (isFileAnswer(headers, true) && d.statusCode < 300) { log('rights: a download was refused'); return answer({ statusLine: 'HTTP/1.1 204 No Content', responseHeaders: {} }); }
      const name = Object.keys(headers).find(k => k.toLowerCase() === 'content-security-policy') || 'Content-Security-Policy';
      headers[name] = [...[].concat(headers[name] || []), SANDBOX];
      answer({ responseHeaders: headers });
    });
    // Copying text, and nothing else: no camera, no microphone, no screen, no reading of what was copied elsewhere.
    s.setPermissionRequestHandler((wc, permission, answer) => answer(permission === 'clipboard-sanitized-write'));
    s.setPermissionCheckHandler((wc, permission) => permission === 'clipboard-sanitized-write');
    s.setDisplayMediaRequestHandler((q, answer) => answer(null));
    s.on('will-download', e => { e.preventDefault(); log('rights: a download was refused'); });
    this.ours = ours;
    return s;
  }

  #area(s) {
    const view = new WebContentsView({ webPreferences: { session: s, sandbox: true, contextIsolation: true, nodeIntegration: false, nodeIntegrationInSubFrames: true, webSecurity: true, focusOnNavigation: false, plugins: false, safeDialogs: true, spellcheck: false,
      disableBlinkFeatures: 'FileSystemAccess,FileSystemAccessLocal,DocumentPictureInPictureAPI' } }), wc = view.webContents;
    view.setBackgroundColor(this.app.ground());
    wc.setWebRTCIPHandlingPolicy('disable_non_proxied_udp');
    this.app.boxes(wc);
    wc.files = new Files(wc, { pdf: true, locks: LOCKS, may: () => { this.app.log('rights: a download was refused'); return false; }, file() {}, failed() {}, chooser: () => this.app.log('rights: an upload was refused'),
      lost: () => { if (this.view === view) { this.app.log('rights: the space could not be watched'); this.lost(); } } });
    const stay = e => { if (e.url !== 'about:blank' && !this.ours(e.url)) { e.preventDefault(); this.app.log('rights: another address was refused'); } };
    wc.on('will-frame-navigate', stay);
    wc.on('will-redirect', stay);
    wc.on('will-attach-webview', e => e.preventDefault());
    wc.setWindowOpenHandler(() => ({ action: 'deny' }));
    wc.on('did-navigate', (e, address) => { if (address !== 'about:blank') view.setBackgroundColor('#ffffff'); });
    wc.on('before-input-event', (e, input) => this.app.onKey(wc, e, input));
    wc.on('leave-html-full-screen', () => this.app.layout());
    wc.on('content-bounds-updated', e => e.preventDefault());
    wc.on('render-process-gone', () => { if (this.view === view) { this.app.log('rights: its page ended by itself'); this.lost(); } });
    return view;
  }

  show(on) { if (!this.view || this.shown === on) return; this.shown = on; this.app.changed(); }

  // What the ERP said about this window: the seconds left, or null while nobody has signed in there yet.
  told(id, left) { if (this.time && id === this.case) { this.time.told(left, this.app.now()); this.tick(); } }

  // Once a second.
  tick() {
    if (!this.view) return;
    const now = this.app.now(), id = this.case;
    if (this.time.over(now)) { this.app.log('rights: the time is over'); this.close(); this.app.tell({ type: 'over', case: id }); return; }
    if (!this.ending && this.time.asks(now)) this.app.tell({ type: 'beat', case: id });
    this.app.strip();
  }

  // Ends them at the server first, by the Desk; then the space goes, also when no answer comes. done: then too.
  end(most = ANSWER_FOR, done) {
    if (!this.view) { if (done) done(); return; }
    if (done) this.#done = done;
    if (this.ending && !done) return;
    this.ending = true;
    clearTimeout(this.#late);
    this.#late = setTimeout(() => { this.app.log('rights: the Desk did not say in time that they ended'); this.close(); }, most);
    this.app.strip();
    if (this.app.tell({ type: 'end', case: this.case }) === false) this.close();
  }
  // The space is of no use any more, and the Desk has them ended.
  lost() { const id = this.case; this.close(); this.app.tell({ type: 'end', case: id }); }

  // The space and everything it kept. id: only this one.
  close(id) {
    const { view, session: s } = this, done = this.#done;
    if (!view || (id !== undefined && id !== this.case)) return;
    clearTimeout(this.#late);
    this.#done = null;
    Object.assign(this, { case: '', view: null, session: null, time: null, shown: false, ending: false });
    this.app.removeView(view);
    if (!view.webContents.isDestroyed()) { view.webContents.files.end(); view.webContents.close({ waitForBeforeUnload: false }); }
    this.#old.add(s);
    this.app.log('rights: closed');
    this.app.changed();
    this.clear().catch(() => {});
    if (done) done();
  }
  // Ends when all of it is cleared, also what an earlier call could not clear.
  clear() {
    return Promise.all([...this.#old].map(async s => {
      try {
        await Promise.all([s.clearData(), s.clearStorageData(), s.clearCache(), s.clearAuthCache(), s.clearHostResolverCache(), s.closeAllConnections()]);
        this.#old.delete(s);
      } catch (e) { this.app.log('rights: what the space kept is not cleared'); throw e; }
    }));
  }
  wipe() { this.close(); return this.clear(); }
  // The node began again: the same way in, at its new place.
  proxied() { return this.session ? this.app.proxy(this.session) : Promise.resolve(); }
}

module.exports = { Rights, ANSWER_FOR };
