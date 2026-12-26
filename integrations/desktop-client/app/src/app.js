// The window and everything in it: the Desk, our own pages over it, the outside websites below the Desk's bar, the icon beside the
// clock, updates and the end. The rules are in core.js; here is only what Electron and Windows are asked to do.
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { webFrameMain, app, BaseWindow, WebContentsView, Menu, Tray, clipboard, desktopCapturer, dialog, ipcMain, powerMonitor, screen, session, shell } = require('electron');
const core = require('./core.js');
const { isFileAnswer } = require('./web.js');
const { Files, again } = require('./files.js');
const { Node } = require('./node.js');
const { Outside } = require('./outside.js');
const win = require('./win.js');

const SETTLED = 3000;      // milliseconds a page of a sign-out or a sign-in has been there: nothing of the sign-out is on its way any more
const STRIP = 22, BAR = 44, FIND = 340, NOTE_SECONDS = 20, MINUTE = 60000, CLICK = 5000;
const { up } = win;
const lives = view => !!view && !!view.webContents && !view.webContents.isDestroyed();      // a closed view has none

class App {
  // start: {config or null, root, version, folder (the program's), pages (their folder), away, checks (the build machine's own)}
  constructor(start) {
    Object.assign(this, start);
    this.configured = !!start.config;
    this.config = start.config || { name: '', product: '', sites: [], hostNames: [], hosts: [], deskOrigin: '', desk: '', sign_in_site: '', chat_site: '', call_server: '', hasNode: false, offline_hours: 12 };
    this.data = path.join(this.root, 'data');
    this.drop = path.join(this.data, 'drop');
    this.logger = new win.Log(this.data);
    this.proxy = new core.ProxyRule(this.config.hostNames);
    this.hold = new core.KeyHold();
    this.requests = new core.FileRequests();
    this.question = new core.SupportQuestion();
    this.notices = new core.Notices();
    this.offline = new core.OfflineCopy();
    this.pauseWait = new core.PauseWait(this.checks.pauseWait);
    // pages of ours: name of the slot -> {view, page, state, ready}
    this.slots = {};
    this.taken = new Set();
    this.clicks = new WeakMap();
    this.state = { deskLoaded: false, deskTrying: false, deskEver: false, deskFailed: false, deskReady: false, leftDesk: false, signIn: false, signInFailed: false, bluetooth: 'unknown', bluetoothAt: 0, bluetoothAsked: false,
      retries: 0, retryAt: 0, lostAt: 0, needsApproval: false, code: '', connected: false, open: false, paused: false, tooOld: false, updateState: '', ready: '', pauseWaits: false, pauseAt: 0, asking: false, forPause: false, thenUpdate: false,
      unsaved: [], filesAt: 0, checkAt: 0, helper: null, calls: { port: 0, password: '' }, chatsEnd: 0, chatsGo: false, noteLeft: 0, note: '', on: null, barSaid: false, noticeKind: '', ending: false, picking: null, finding: null, bar: BAR, turn: 0 };
    this.chats = new Set();
    this.emptying = new Set();      // Chat's frames that have not become an empty page yet, after a sign-out
    this.altF4 = this.altSpace = -Infinity;
    this.covers = { seq: 0, desk: null, place: '', waiting: new Map() };
    this.deskTop = 0;
    this.watch = new core.DeskWatch();
    this.opened = this.allowed = this.tooLate = '';      // the view that the Desk opened as a helper; the question that got a yes and has no view yet; one whose page left in between
    this.who = {};      // the ERP's sign-in and user when the Desk was there last: {sid, user}, only in memory
    this.wiping = null;
    this.incomplete = false;      // the last wipe did not finish: its mark stays
    this.touched = false;      // somebody has clicked or typed in this page
    this.passkeys = 0;      // questions for a passkey that are open
    this.due = null;      // after a sign-out, until what the person left is wiped: {told: a page said so, since: when the Desk was left}
    this.navAt = 0;
    this.cookieAt = new Map();
  }
  log(text) { this.logger.write(text); }

  // ---- the window ----------------------------------------------------------------------------------------------------

  async run() {
    const s = this.state;
    fs.mkdirSync(this.drop, { recursive: true });
    this.emptyDrop();
    const at = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).bounds;
    const w = this.window = new BaseWindow({ ...at, show: false, frame: false, title: this.config.name, backgroundColor: '#ffffff', resizable: true, maximizable: false, fullscreenable: true, roundedCorners: false, thickFrame: false });
    // Alt+F4 does nothing; Close in the taskbar's menu puts the window away.
    w.on('close', e => { if (!s.ending) { e.preventDefault(); if (up() - this.altF4 > 1000) this.putAway(); } });
    // Alt+Space comes here and not as a key. Held down it comes again and again, the command box once.
    w.on('system-context-menu', e => {
      e.preventDefault();
      const again = up() - this.altSpace < 700;
      this.altSpace = up();
      const f = this.front, web = !!this.outside && !!f && this.outside.has(f.webContents);
      this.taken.add('Space');      // its keyUp still comes, and no page hears it
      if (!again && f) this.deskKey('commands', web ? 'web' : f === this.desk ? 'desk' : 'page');
    });
    w.on('minimize', () => { this.awayChanged(true); if (this.outside) this.outside.look(); });
    w.on('restore', () => { this.fit(); this.awayChanged(false); });
    w.on('show', () => { if (!w.isMinimized() && !this.firstAt) this.awayChanged(false); });
    w.on('focus', () => { this.focus(); this.questionShown(); });
    w.on('blur', () => this.question.hidden());
    w.on('resize', () => this.layout());
    w.on('query-session-end', () => { if (this.session) this.session.cookies.flushStore().catch(() => {}); });
    w.on('session-end', () => { this.log('window: Windows ends the session'); this.end(true); });
    screen.on('display-metrics-changed', () => this.fit());
    screen.on('display-removed', () => this.fit());
    this.awayNow = null;
    await this.sessions();
    this.listen();
    this.showPage('strip', 'strip', {});
    this.refresh();
    // Put away from the start: minimised out of sight and without taking the keyboard. A window that was never shown would take it.
    if (this.away) {
      this.firstAt = at;
      w.setBounds({ ...at, y: Math.max(...screen.getAllDisplays().map(d => d.bounds.y + d.bounds.height)) + 100 });
      w.showInactive();
      w.minimize();
      this.awayChanged(true);
    } else { w.show(); this.fit(); w.focus(); }
    if (!this.configured) { this.timer = setInterval(() => this.tick(), 1000); return; }
    if (this.config.hasNode) this.startNode();
    this.timer = setInterval(() => this.tick(), 1000);
    this.tick();
  }

  fit() {
    const w = this.window;
    if (this.state.ending || w.isMinimized() || !w.isVisible()) return;
    const at = this.firstAt || screen.getDisplayMatching(w.getBounds()).bounds, now = w.getBounds();
    this.firstAt = null;
    if (w.isFullScreen() && (now.width !== at.width || now.height !== at.height || now.x !== at.x || now.y !== at.y)) w.setFullScreen(false);
    if (!w.isFullScreen()) { w.setBounds(at); w.setFullScreen(true); }
    this.layout();
  }

  // From the top: our strip with Close, support's strip, then the Desk or a page of ours; the outside websites from the Desk's bar down.
  layout() {
    const w = this.window;
    if (!w || w.isDestroyed() || w.isMinimized()) return;
    const [width, height] = w.getContentSize(), slots = this.slots, on = n => slots[n] && slots[n].page;
    if (height <= 0) return;
    const put = (view, x, y, a, b) => { if (lives(view)) view.setBounds({ x, y, width: Math.max(0, a), height: Math.max(0, b) }); };
    const whole = this.full && !on('page') ? this.full : null;      // a video or a picture a page shows full screen: support's strip stays
    let top = whole ? 0 : STRIP, bottom = height;
    put(slots.strip && slots.strip.view, 0, 0, width, STRIP);
    if (on('support')) { put(slots.support.view, 0, top, width, BAR); top += BAR; }
    if (on('note')) { bottom -= BAR; put(slots.note.view, 0, bottom, width, BAR); }
    put(this.desk, 0, top, width, (whole ? height : bottom) - top);
    this.deskTop = top;
    put(slots.page && slots.page.view, 0, top, width, bottom - top);
    const out = this.outside, front = out && this.deskInFront() ? out.front : null, shown = !!out && out.shown && this.deskInFront(), from = top + this.state.bar;
    put(slots.web && slots.web.view, 0, from, width, front ? BAR : bottom - from);
    if (slots.web) slots.web.view.setVisible(shown);
    if (out) for (const v of out.views) { v.setVisible(v === front); if (v === front) put(v, 0, from + BAR, width, bottom - from - BAR); }
    if (slots.find) put(slots.find.view, width - FIND - 20, (front ? from + BAR : top) + 4, FIND, BAR);
    this.stack(front, whole);
    this.coverAgain();
  }

  // Lowest first. Support's strip and Close are above everything a page can draw.
  stack(front, whole) {
    const s = this.slots, order = [this.desk, s.web && s.web.view, front, s.page && s.page.view, s.find && s.find.view, s.note && s.note.view, s.strip && s.strip.view, s.support && s.support.view].filter(Boolean);
    if (whole) { order.splice(order.indexOf(whole), 1); order.splice(order.length - (s.support ? 1 : 0), 0, whole); }
    const now = this.window.contentView.children.filter(v => order.includes(v));
    if (now.length === order.length && now.every((v, i) => v === order[i])) return;
    for (const v of order) this.window.contentView.addChildView(v);
  }
  removeView(view) { if (this.full === view) this.full = null; if (!this.window.isDestroyed()) this.window.contentView.removeChildView(view); }

  get front() {
    const s = this.slots;
    if (s.page && s.page.page) return s.page.view;
    return (this.outside && this.deskInFront() && this.outside.shown && (this.outside.front || (s.web && s.web.view))) || this.desk;
  }
  focus() { const v = this.front; if (lives(v) && this.window.isFocused()) v.webContents.focus(); }
  putAway() { if (!this.state.ending) this.window.minimize(); }
  bring() {
    if (this.state.ending) return;
    const w = this.window;
    if (w.isMinimized()) w.restore();
    w.show();
    this.fit();
    w.focus();
    app.focus();
    this.focus();
  }

  awayChanged(away) {
    if (away === this.awayNow) return;
    const s = this.state, first = this.awayNow === null;
    this.awayNow = this.away = away;
    this.trayShown(away);
    if (!away) s.noticeKind = '';
    if (!first || away) this.log(away ? 'window: put away' : 'window: in front');
    this.tellDesk('visible', !away);
    this.sayWindow();
    s.barSaid = false;      // the node starts anew at each of these
    if (away) { this.question.hidden(); this.cancelPick(); return; }
    this.forgetAway();
    this.refresh();
    this.questionShown();
    this.sayBar();
    this.focus();
  }
  sayWindow() { if (this.node) this.node.send({ t: 'window', hwnd: this.hwnd(), visible: !this.away }); }
  hwnd() { return this.window.getNativeWindowHandle().readBigUInt64LE(0).toString(); }

  // The node sends no picture before it knows that the person sees the strip, and ends the view when the strip goes. While the window
  // is put away there is nothing to say: the node shows nothing then, and wants to hear it again afterwards.
  sayBar() {
    const s = this.state, slot = this.slots.support;
    if (!s.on || this.away || !this.node) return;
    const shown = !!slot && slot.page === 'support-bar' && slot.ready && this.window.isVisible() && !this.window.isMinimized();
    if (shown === s.barSaid) return;
    s.barSaid = shown;
    this.node.send({ t: 'support_bar', id: s.on.id, shown });
  }
  // The question came up, changed or came out from behind something: both sides count its second from here.
  questionShown() {
    const slot = this.slots.page;
    if (!this.question.open || !slot || slot.page !== 'support-ask' || !slot.ready || !this.window.isFocused()) return;
    this.question.shown(up());
    this.tellPage(slot);
  }

  // ---- the icon beside the clock, and notifications ------------------------------------------------------------------

  trayShown(show) {
    if (!show) { if (this.tray) this.tray.destroy(); this.tray = null; return; }
    if (this.tray || !this.icon) return;      // the icon comes a moment after the start: tick tries again
    try { this.tray = new Tray(this.icon); } catch { return; }
    this.tray.setToolTip(this.config.name);
    this.tray.on('click', () => this.bring());
    this.tray.on('balloon-click', () => { const kind = this.state.noticeKind; this.bring(); if (kind) this.openNotice(kind); });
    this.tray.setContextMenu(Menu.buildFromTemplate([{ label: 'Open', click: () => this.bring() }, { label: 'Quit', click: () => this.quit(true, false) }]));
  }
  notice(kind) {
    if (!this.tray) return;
    this.state.noticeKind = kind;
    this.tray.displayBalloon({ iconType: 'none', title: '', content: core.noticeText(kind), noSound: false, respectQuietTime: true });
    this.log('notice: ' + kind);
  }
  // The window may have left the Desk meanwhile, for the page after a sign-in that ended: nobody hears us there, so the Desk is loaded
  // again, which leads to the sign-in.
  openNotice(kind) {
    if (this.stopped || !this.desk) return;
    if (this.onDesk()) { this.tellDesk('open', kind); return; }
    this.log('notice: the window had left the Desk');
    this.state.deskLoaded = this.state.deskTrying = false;
    this.state.retryAt = 0;
    this.tick();
    this.refresh();
  }

  // ---- sessions: what may leave, and what a page may ask ---------------------------------------------------------------

  async sessions() {
    // Our own pages: from the folder beside the program, in a session that reaches nothing else.
    const own = this.ownSession = session.fromPartition('wc-pages', { cache: false });
    await own.setProxy({ mode: 'fixed_servers', proxyRules: `http://127.0.0.1:${core.ProxyRule.DEAD_PORT}`, proxyBypassRules: '<-loopback>' });
    own.protocol.handle('https', q => {
      const a = core.parseAddress(q.url), file = a && a.origin === core.PAGES ? a.path.slice(1) : '', type = core.pageFileType(file);
      let body = null;
      if (type && q.method === 'GET') try { body = fs.readFileSync(path.join(this.pages, file)); } catch { /* there is none */ }
      return new Response(body, { status: body ? 200 : 404, headers: { 'content-type': (type || 'text/plain') + '; charset=utf-8', 'x-content-type-options': 'nosniff', 'cache-control': 'no-store', 'cross-origin-resource-policy': 'same-origin' } });
    });
    own.setPermissionRequestHandler((wc, p, answer) => answer(false));
    own.setPermissionCheckHandler(() => false);
    own.on('will-download', e => e.preventDefault());
    own.registerPreloadScript({ type: 'frame', filePath: path.join(__dirname, 'preload-page.js') });
    if (!this.configured) return;

    const s = this.session = session.fromPartition('persist:desk', { cache: false }), { config } = this;      // the sign-in stays over a restart; what pages load, opened files too, never comes to the disk
    s.setSpellCheckerEnabled(false);      // its word lists come from outside servers
    s.setDownloadPath(this.drop);
    for (const f of ['preload-common.js', 'preload-desk.js']) s.registerPreloadScript({ type: 'frame', filePath: path.join(__dirname, f) });
    await this.useProxy(null);
    await this.nameUs();
    this.who = await this.person();
    s.cookies.on('changed', (e, cookie, cause, removed) => { const key = core.cookieKey(cookie); if (removed) this.cookieAt.delete(key); else this.cookieAt.set(key, up()); });
    // However it goes, by a sign-out or by a site that clears its things, it comes back. Our own setting of it is an "overwrite".
    s.cookies.on('changed', (e, cookie, cause, removed) => { if (removed && cookie.name === core.CLIENT_COOKIE && cause !== 'overwrite') this.nameUs(); });
    // The second lock on where a page goes: the first (will-frame-navigate) says no before the page is left.
    s.webRequest.onBeforeRequest((d, answer) => {
      if (d.resourceType !== 'mainFrame' && d.resourceType !== 'subFrame') return answer({});
      const ok = core.decide(config, { address: d.url, frame: d.resourceType === 'subFrame' }) === 'load';
      if (ok) this.requests.asked(d.url); else this.log('site: a page load was refused, ' + core.kindOf(config, d.url));
      answer({ cancel: !ok });
    });
    s.webRequest.onErrorOccurred(d => this.requests.failed(d.url, d.url));
    const captures = types => types.map(t => (t === 'video' ? 'camera' : t === 'audio' ? 'microphone' : 'other'));
    const may = (permission, address, types) => {
      const ours = core.isOurs(config, address);
      switch (permission) {
        case 'media': return core.mayCapture(config, address, captures(types)) === 'give';
        case 'display-capture': return core.mayCapture(config, address, ['screen']) === 'pick';
        case 'speaker-selection': return core.isChat(config, address);
        case 'clipboard-read': case 'clipboard-sanitized-write': case 'fullscreen': return ours;
        // The Desk's and Chat's ways to the node on this PC.
        case 'local-network-access': case 'loopback-network': return core.originOf(address) === config.deskOrigin || core.isChat(config, address);
      }
      return false;
    };
    s.setPermissionRequestHandler((wc, permission, answer, d) => {
      const yes = may(permission, d.requestingUrl || '', d.mediaTypes || ['other']);
      if (!yes) this.log('permission: refused, ' + permission);
      answer(yes);
    });
    s.setPermissionCheckHandler((wc, permission, origin, d) => may(permission, (d && d.securityOrigin) || (d && d.requestingUrl) || origin || '', d && (d.mediaType === 'video' || d.mediaType === 'audio') ? [d.mediaType] : ['other']));
    s.setDisplayMediaRequestHandler((q, answer) => {
      if (q.frame && core.mayCapture(config, q.frame.origin, ['screen']) === 'pick') this.pickScreen(answer);
      else { this.log('permission: screen refused'); answer(null); }
    });
    s.on('will-download', (e, item, wc) => { e.preventDefault(); this.emptyDrop(); this.lateFile(item.getURLChain(), item.getFilename(), wc); });

    this.outside = new Outside({
      config, log: t => this.log(t), layout: () => { this.layout(); this.webPage(); }, tell: (event, bytes) => this.tellDesk('web', event, bytes), removeView: v => this.removeView(v),
      onKey: (wc, e, input) => this.onKey(wc, e, input, 'web'), window: () => this.window, calm: () => this.window.isVisible() && !this.window.isMinimized() && this.deskInFront() && !this.pageNow()[0] && !this.question.open && !this.stopped && !s.ending, emptyDrop: () => this.emptyDrop(), filter: this.checks.filter, fit: () => { this.fit(); this.layout(); },
    }, { never: path.join(__dirname, 'web_never.json'), dropFolder: this.drop });
    await this.outside.start();
  }

  nameUs() { const c = core.clientCookie(this.config); return c && !this.state.ending ? this.session.cookies.set(c).catch(() => this.log('sign-in: the name of this program could not be left')) : Promise.resolve(); }

  // The bytes a cancelled download leaves for a moment: in our own folder, and never for long.
  emptyDrop() {
    const empty = () => { try { for (const f of fs.readdirSync(this.drop)) fs.rmSync(path.join(this.drop, f), { force: true, recursive: true }); } catch { /* at the next one */ } };
    empty();
    setTimeout(empty, 2000);
  }

  async useProxy(port, password) {
    this.proxy = new core.ProxyRule(this.config.hostNames, port || 0, password);
    this.state.open = !!port;
    if (this.config.hostNames.length) await this.session.setProxy({ mode: 'pac_script', pacScript: this.proxy.address() });
    await this.session.clearAuthCache();
    await this.session.closeAllConnections();
  }

  // Whose answer to a password question it is: the node's proxy, the outside filter, and nobody else.
  passwordFor(info, wc) {
    if (this.outside && (!wc || this.outside.has(wc))) { const a = this.outside.answer(info); if (a) return a; }
    const password = this.proxy.answer(info);
    if (password !== null) return { user: core.ProxyRule.USER, password };
    this.log(info.isProxy ? "proxy: a question that is not our node's was refused" : "page: a site's own password question was refused");
    return null;
  }

  // ---- what the pages say ----------------------------------------------------------------------------------------------

  listen() {
    const deskFrame = e => e.senderFrame && this.desk && e.sender === this.desk.webContents ? e.senderFrame : null;
    const top = e => { const f = deskFrame(e); return !!f && !f.parent && f.origin === this.config.deskOrigin; };
    const parsed = text => { try { return typeof text === 'string' && text.length <= core.CALL_MOST ? JSON.parse(text) : null; } catch { return null; } };
    ipcMain.on('wc', (e, name, args) => {
      if (this.state.ending) return;
      const slot = Object.values(this.slots).find(x => x.view.webContents === e.sender);
      if (slot && e.senderFrame && !e.senderFrame.parent && e.senderFrame.origin === core.PAGES) return this.pageSaid(slot, name, parsed(args));
      if (!top(e)) { this.log('bridge: refused, not from its page'); return; }
      const call = core.parseDeskCall(name, parsed(args));
      if (call) this.deskSaid(call); else this.log('bridge: a call was refused');
    });
    ipcMain.on('wc-give', (e, n, name, bytes) => {
      if (!top(e) || !core.isCount(n)) return;
      const ok = this.outside && !this.state.ending && typeof name === 'string' && bytes;
      Promise.resolve(ok ? this.outside.give(name, Buffer.from(bytes)) : 'no_file').then(code => this.answerDesk(n, code));
    });
    ipcMain.on('wc-bar', (e, down) => { if (top(e) && Number.isFinite(down)) { this.state.bar = Math.min(300, Math.max(0, Math.round(down * this.desk.webContents.zoomFactor))) || BAR; this.layout(); } });
    ipcMain.on('wc-taken', (e, to, whole) => {
      const f = deskFrame(e);
      e.returnValue = !!f && typeof to === 'string' && this.deskRuns() && (!!whole || (!!f.parent && !f.parent.parent)) && core.takenLink(this.config, to, whole ? null : f.url);
    });
    ipcMain.on('wc-passkey', (e, open) => { if (lives(this.desk) && e.sender === this.desk.webContents) this.passkeys = Math.max(0, this.passkeys + (open ? 1 : -1)); });
    ipcMain.on('wc-turn', e => { e.returnValue = this.state.turn; });
    ipcMain.on('wc-calls', e => { const f = deskFrame(e); if (f && f.origin === this.config.chat_site) { this.chats.add(f); this.giveCalls(f); } });
    ipcMain.on('wc-file', (e, name, bytes) => {
      if (this.outside && this.outside.has(e.sender)) return this.outside.pageFile(e.sender, e.senderFrame, String(name), bytes ? Buffer.from(bytes) : null);
      const f = deskFrame(e);
      if (!f) return;
      if (!core.isOurs(this.config, f.origin)) return this.fileBlocked();
      if (this.requests.closed) return this.log('download: not begun, its person signed out');
      if (bytes) this.file({ name: core.fileName(name), bytes: Buffer.from(bytes), address: f.origin + '/' }); else this.fileFailed();
    });
    ipcMain.on('wc-file-link', e => { if (this.outside && e.senderFrame && this.outside.has(e.sender)) this.outside.fileLink(e.senderFrame); });
    ipcMain.on('wc-click', e => { if (deskFrame(e)) this.clicked(e.sender); });
    ipcMain.on('wc-key', (e, input) => { if (input && typeof input === 'object') this.engineKey(e.sender, e.senderFrame, core.keyOf(input)); });
    app.on('login', (e, wc, details, info, answer) => { e.preventDefault(); const a = this.passwordFor(info, wc); if (a) answer(a.user, a.password); else answer(); });
    // No way round a wrong certificate, and no certificate of the PC goes to a site.
    app.on('certificate-error', (e, wc, address, error, cert, answer) => { e.preventDefault(); this.log(`page: certificate refused, ${error}, ${core.kindOf(this.config, address)}`); answer(false); });
    app.on('select-client-certificate', (e, wc, address, list, answer) => { e.preventDefault(); answer(); });
    powerMonitor.on('lock-screen', () => { if (this.locks) this.locks(true); });
  }

  tellPage(slot) { if (slot.ready && lives(slot.view)) slot.view.webContents.send('wc', 'state', slot.state); }
  onDesk() { const wc = lives(this.desk) && this.desk.webContents; return !!wc && core.originOf(wc.getURL()) === this.config.deskOrigin; }
  tellDesk(name, value, bytes) { if (this.state.deskReady && this.onDesk()) this.desk.webContents.mainFrame.send('wc', name, JSON.stringify(value === undefined ? null : value), bytes); }

  pageSaid(slot, name, args) {
    const call = core.parsePageCall(slot.page, name, args);
    if (!call) { this.log("bridge: a page's call was refused"); return; }
    if (call.what === 'act') { this.act(call.act, call.id, slot); return; }
    slot.ready = true;
    this.tellPage(slot);
    if (slot.page === 'support-ask') this.questionShown();
    if (slot.page === 'support-bar') this.sayBar();
    if (this.slots.page === slot || slot === this.slots.find) { if (this.window.isFocused()) slot.view.webContents.focus(); }
  }

  answerDesk(n, code) { this.tellDesk('answer', code ? { n, ok: false, code } : { n, ok: true }); }

  deskSaid(call) {
    const s = this.state;
    switch (call.what) {
      case 'hello':
        // The next one is in before the last one's things went: those first, then the Desk again.
        if (this.due && this.due.told && core.isDeskPage(this.config, this.desk.webContents.getURL())) { this.loadDesk(); break; }
        s.deskReady = true;
        this.tellDesk('helper', s.helper);
        if (s.ready) this.tellDesk('update', { version: s.ready });
        if (s.on) this.tellDesk('support', { type: 'state', state: 'allowed', helper: s.on.name });
        break;
      case 'notify': if (this.notices.tell(call.kind, call.count, this.away)) this.notice(call.kind); break;
      case 'unsaved': s.unsaved = call.names; if (s.asking) this.refresh(); break;
      case 'keepOffline': this.offline.keep(call.inbox, call.tasks, up()); break;
      case 'signedOut':
        // The one that asks to sign in again is for whoever comes.
        if (this.tray && s.noticeKind !== 'signin') { this.tray.removeBalloon(); s.noticeKind = ''; }
        this.signedOut(true);
        this.leaves(true);
        break;
      case 'held': {
        const f = this.desk.webContents.focusedFrame, next = this.hold.said(call.id, call.state, !!f && !f.parent, up());
        if (next === 'type') this.askHeld(this.hold.take());
        if (next === 'ask') setTimeout(() => { if (!s.ending && String(this.hold.number) === call.id) this.askHeld(''); }, 10);
        break;
      }
      case 'lock': this.lock(); break;
      case 'restartForUpdate': if (s.ready) this.quit(true, true); break;
      case 'web.sites': if (!this.outside.setSites(call.sites)) this.log('web: the list was refused'); break;
      case 'web.open': {
        const code = this.outside.open(call.id);
        if (!code) { this.webPage(); this.refresh(); this.focus(); }
        this.answerDesk(call.n, code);
        break;
      }
      case 'web.show': this.outside.show(); this.focus(); break;
      case 'web.hide': this.outside.hide(); this.focus(); break;
      case 'support.open': this.opened = call.id; this.watch.begins(); if (this.node) this.node.send({ t: 'support_open', id: call.id }); else this.tellDesk('support', { type: 'ended', reason: 'lost' }); break;
      case 'support.close': this.opened = ''; if (this.node) this.node.send({ t: 'support_close' }); break;
      case 'support.cover': this.cover(call.cover); break;
    }
  }

  // The Desk knows its own page only: its boxes are moved to where that page stands in our window, and what lies over it (a page of
  // ours, an outside website, a page over the whole screen, the find bar) is covered here, whatever the Desk says. The numbers to the node are our own.
  cover(c) {
    if (!this.node || !this.state.on) { this.tellDesk('cover', { seq: c.seq, ok: false }); return; }
    this.covers.desk = c;
    this.sendCover(c.seq);
  }
  sendCover(seq) {
    const s = this.state, k = this.covers, scale = screen.getDisplayMatching(this.window.getBounds()).scaleFactor, all = !k.desk || k.desk.all || this.overDesk();
    const boxes = all ? [] : core.moveBoxes(k.desk.boxes, this.deskTop * scale), [width, height] = this.window.getContentSize();
    const hidden = all || boxes.some(b => b[2] * b[3] > width * height * scale * scale / 4);
    if (seq !== undefined) k.waiting.set(k.seq + 1, seq);
    this.node.send({ t: 'support_cover', seq: ++k.seq, all, boxes });
    if (hidden !== s.on.covered) { s.on.covered = hidden; this.refresh(); }
  }
  overDesk() { return !this.deskInFront() || this.outside.shown || !!this.full || this.watch.covered || !!(this.slots.find && this.slots.find.page); }
  // The Desk moved or something came over it: everything is covered until the Desk has said anew where its boxes are.
  coverAgain() {
    const k = this.covers, now = this.deskTop + ' ' + this.overDesk();
    if (!this.state.on || !this.node || k.place === now) return;
    if (k.place.split(' ')[0] !== String(this.deskTop)) k.desk = null;
    k.place = now;
    this.sendCover();
  }

  // The Desk's page went away: another document, closed, crashed, or it does not answer. Nobody says any more what may not be seen: covered first, then closed.
  pageGone() {
    if (!this.watch.left()) return;
    this.coverAgain();
    if (!this.node || !(this.state.on || this.opened || this.allowed)) return;
    this.log("support: the Desk's page went away");
    this.node.send({ t: 'support_close' });
    this.tooLate = this.allowed;
    this.opened = this.allowed = '';
  }
  watchDesk() {
    const id = () => (this.state.on ? this.state.on.id : this.opened);
    if (!id() || !lives(this.desk)) return;
    const wc = this.desk.webContents, view = id(), what = this.watch.tick(up());
    if (what === 'ask') wc.executeJavaScript('0').then(() => { if (id() === view) { this.watch.answered(); this.coverAgain(); } }, () => {});
    if (what === 'gone') this.pageGone(); else this.coverAgain();
  }

  signedOut(pageStays) {
    const s = this.state;
    s.turn++;
    this.offline.clear();
    this.notices.clear();
    s.unsaved = [];
    // The node ends an open question or view by itself then, with the reason "signed_out": nothing of ours may come before it.
    this.question.clear();
    s.on = null;
    this.opened = this.allowed = '';
    // First of all: the node ends the calls and takes no old password any more, however long Chat's old page stays.
    if (this.node) s.calls.password = this.node.signedOut();
    this.endChats();
    this.requests.signedOut(pageStays);
    s.noteLeft = 0;
    this.cancelPick();
    this.closeFind();
    if (this.outside) this.outside.wipe();
    this.nameUs();
    this.refresh();
  }

  // What our sites keep in the engine (sign-ins, lists, drafts, what works without a connection) goes at a sign-out, as on a thin client: the next
  // person may sit at the same PC. Not at once: the Desk's sign-out still needs it, and so does each app's own. It goes when the Desk has been
  // left and the page after it is quiet, when nothing can be reached, or before the Desk comes again. The Desk asks about files and unsaved work before
  // it says that somebody signs out.
  leaves(told) {
    if (!this.due) {
      if (!this.holds) return;
      this.due = { told: false, since: null };
      if (!win.markOut(this.data)) this.log('sign-out: its mark could not be written');
    }
    if (told) this.due.told = true;
    if (!core.isDeskPage(this.config, this.desk.webContents.getURL())) this.due.since ??= this.navAt;
  }
  settle() {
    clearTimeout(this.settling);
    if (this.due && this.due.since !== null) this.settling = setTimeout(() => this.wipe(), SETTLED);
  }
  async person() {
    const of = async name => { const [c] = await this.session.cookies.get({ url: this.config.deskOrigin, name }).catch(() => []); return c ? c.value : ''; };
    return { sid: await of('sid'), user: await of('user_id') };
  }
  // Somebody is in the Desk. When no page said that the last one signed out, and the ERP names the same user, only a sign-in was renewed. Anybody
  // else gets the Desk again, after the wipe.
  async arrived() {
    const before = this.wiping, who = await this.person(), wiping = before || this.wiping;
    if (this.state.ending) return;
    if (!this.due && !wiping && this.holds && !core.samePerson(this.who, who)) { win.markOut(this.data); this.due = { told: true, since: this.navAt }; this.loadDesk(); return; }      // by redirects alone
    const due = this.due;
    if (wiping) { await wiping; if (!this.state.ending) this.loadDesk(); return; }
    if (due && due.told) return;
    if (due && !core.samePerson(this.who, who)) { due.told = true; this.loadDesk(); return; }
    this.who = who;
    this.due = null;
    clearTimeout(this.settling);
    this.holds = true;
    if (!this.incomplete) win.markIn(this.data);
    // What the version on CEF kept, its sign-in too. Only now: until this one works, that one is the way back.
    if (!this.oldGone) fs.rm(path.join(this.data, 'profile'), { recursive: true, force: true, maxRetries: 3 }, e => { if (e) this.log(`files: the old profile stays, ${e.code}`); });
    this.oldGone = true;
  }
  wipe() { return this.wiping ??= this.wipeNow().finally(() => { this.wiping = null; }); }
  async wipeNow() {
    const due = this.due, s = this.session;
    clearTimeout(this.settling);
    if (!due) return;
    this.holds = false;
    this.who = {};
    const since = due.since === null ? up() : due.since, at = lives(this.desk) ? this.desk.webContents.getURL() : '';
    const kept = async () => core.cookiesToGo((await s.cookies.get({})).map(c => ({ ...c, at: this.cookieAt.get(core.cookieKey(c)) || 0 })), since);
    const go = await kept().catch(() => []);
    for (const c of go) await s.cookies.remove(`https://${c.domain.replace(/^\./, '')}${c.path}`, c.name).catch(() => {});
    const done = await Promise.allSettled([s.clearStorageData({ storages: ['filesystem', 'indexdb', 'localstorage', 'shadercache', 'websql', 'serviceworkers', 'cachestorage'] }), s.clearCache(), s.clearCodeCaches({}), s.clearHostResolverCache(), s.cookies.flushStore()]);
    if (lives(this.desk)) this.desk.webContents.navigationHistory.clear();
    const left = await kept().catch(() => [1]);
    this.incomplete = !!left.length || done.some(d => d.status !== 'fulfilled');
    this.due = null;
    this.log('sign-out: what our sites kept is wiped' + (this.incomplete ? ', not all of it' : ''));
    // The sign-in page in front had begun with a cookie of before: it begins again, but never under somebody's hands.
    const here = lives(this.desk) ? this.desk.webContents.getURL() : '';
    if (!this.state.ending && !this.touched && !this.passkeys && at && here === at && core.atSignIn(this.config, at) && go.some(c => core.reaches(c, at))) this.loadDesk();
  }

  async lock() {
    const done = ok => { if (!this.locks) return; this.locks = null; clearTimeout(late); this.log(ok ? 'lock: Windows locks' : 'lock: Windows said no'); this.tellDesk('locked', { ok }); };
    if (this.locks) { this.tellDesk('locked', { ok: false }); return; }
    const late = setTimeout(() => done(false), 4000);
    this.locks = done;
    if (this.checks.noLock) return;
    win.lock();
  }

  act(name, id, slot) {
    const s = this.state;
    switch (name) {
      case 'put_away': this.putAway(); break;
      case 'sign_in': s.deskLoaded = false; this.loadDesk(); this.refresh(); break;
      case 'bluetooth_settings': shell.openExternal('ms-settings:bluetooth').catch(() => {}); break;
      case 'update_now': case 'retry': this.update(false); break;
      case 'close':
        if (slot.page === 'download') { s.noteLeft = 0; this.refresh(); } else if (slot.page === 'find') this.closeFind(); else if (slot.page === 'pick') this.cancelPick();
        else if (s.paused) this.putAway();      // it goes on looking whether the pause is over
        else this.end();
        break;
      case 'allow': case 'decline': {
        const allow = name === 'allow';
        if (!this.question.counts(allow, id, up()) || (allow && !this.window.isFocused())) { this.log('support: an answer too early or to another question does not count'); return; }
        if (this.node) this.node.send({ t: 'support_answer', id, allow });
        this.allowed = allow ? id : '';
        if (allow) this.watch.begins();
        this.question.clear();
        this.refresh();
        break;
      }
      case 'end_support': if (s.on && this.node) this.node.send({ t: 'support_end', id: s.on.id }); s.on = null; this.refresh(); break;
      case 'keep_working': s.asking = s.forPause = false; this.refresh(); break;
      case 'close_anyway': {
        const forPause = s.forPause;
        s.asking = s.forPause = false;
        s.unsaved = [];
        if (forPause) this.readUpdateFiles(); else this.quit(false, s.thenUpdate);
        break;
      }
      case 'open_site': if (!this.outside.open(id)) { this.webPage(); this.focus(); } break;
      case 'show_site': this.outside.activate(id === '-' ? '' : id); this.webPage(); this.focus(); break;
      case 'close_site': this.outside.close(id); this.webPage(); this.focus(); break;
      case 'pick': this.picked(id); break;
      case 'find': case 'find_next': case 'find_before': this.find(name, id); break;
    }
  }

  // ---- what is in front ------------------------------------------------------------------------------------------------

  get stopped() { return this.state.paused || this.state.tooOld; }
  get leaving() { return this.state.ending || this.stopped || up() < this.state.chatsEnd; }
  deskInFront() { return !!this.desk && !(this.slots.page && this.slots.page.page); }
  deskRuns() { return !this.stopped && this.state.deskReady && !this.state.leftDesk && this.onDesk(); }

  pageNow() {
    const s = this.state;
    if (!this.configured) return ['not-set-up', {}];
    if (s.paused) return ['paused', { product: this.config.name }];
    if (s.tooOld) return ['too-old', { code: s.updateState }];
    if (s.asking) {
      if (!s.forPause) return ['unsaved', { items: s.unsaved }];
      const at = new Date(s.pauseAt);
      return ['unsaved', { items: s.unsaved, until: `${String(at.getHours()).padStart(2, '0')}:${String(at.getMinutes()).padStart(2, '0')}`, product: this.config.name }];
    }
    if (this.question.open) return ['support-ask', { name: this.question.name, id: this.question.id }];
    if (s.picking) return ['pick', { items: s.picking.items }];
    if (s.needsApproval) return ['approval', { code: s.code }];
    if ((s.deskFailed || (s.lostAt && up() - s.lostAt > 5000)) && s.deskEver) { this.offline.check(up(), this.config.offline_hours); return ['offline', { items: this.offline.items() }]; }
    if (!s.deskLoaded) return ['start', {}];
    if (s.signInFailed) return ['signin-failed', {}];
    if (s.signIn && (s.bluetooth === 'off' || s.bluetooth === 'none')) return ['no-bluetooth', { code: s.bluetooth }];
    return ['', {}];
  }

  refresh() {
    const s = this.state;
    if (s.ending || !this.window) return;
    const [page, state] = this.pageNow();
    if (page) this.showPage('page', page, state); else this.hidePage('page');
    if (s.on) this.showPage('support', 'support-bar', { name: s.on.name, code: s.on.covered ? 'covered' : '' }); else this.hidePage('support');
    if (s.noteLeft) this.showPage('note', 'download', { code: s.note }); else this.hidePage('note');
    this.webPage();
    this.layout();
    if (this.outside) this.outside.look();
  }
  webPage() { if (this.outside && (this.outside.shown || (this.slots.web && this.slots.web.page))) this.showPage('web', 'web', this.outside.state); }

  hidePage(name) {
    const slot = this.slots[name];
    if (!slot || !slot.page) return;
    slot.page = slot.state = '';      // the last copy does not stay in a page nobody sees
    slot.ready = false;
    slot.view.setVisible(false);
    if (lives(slot.view)) slot.view.webContents.loadURL('about:blank').catch(() => {});
    this.layout();
    this.focus();
  }

  showPage(name, page, more) {
    const state = JSON.stringify({ page, ...more });
    let slot = this.slots[name];
    if (!slot) {
      const view = new WebContentsView({ webPreferences: { session: this.ownSession, sandbox: true, contextIsolation: true, nodeIntegration: false, focusOnNavigation: false, backgroundThrottling: false, spellcheck: false } });
      slot = this.slots[name] = { view, page: '', state: '', ready: false };
      const wc = view.webContents;
      const only = e => { if (e.url !== 'about:blank' && !(e.isMainFrame && core.originOf(e.url) === core.PAGES)) e.preventDefault(); };
      wc.on('will-frame-navigate', only);
      wc.on('will-redirect', e => e.preventDefault());
      wc.setWindowOpenHandler(() => ({ action: 'deny' }));
      wc.on('before-input-event', (e, input) => this.onKey(wc, e, input, 'page'));
      wc.on('render-process-gone', () => { this.log('page: its process ended by itself'); slot.page = ''; setTimeout(() => { if (name === 'strip') this.showPage('strip', 'strip', {}); else this.refresh(); }, 1000); });
      wc.on('content-bounds-updated', e => e.preventDefault());
    }
    if (slot.page !== page) {
      if (page !== 'strip') this.log('page: ' + page);
      Object.assign(slot, { page, state, ready: false });
      slot.view.webContents.loadURL(`${core.PAGES}/${page}.html`).catch(() => {});
      slot.view.setVisible(true);
      this.layout();
      if (name === 'page' || name === 'find') this.focus();
    } else if (slot.state !== state) {
      slot.state = state;
      if (page === 'support-ask') this.questionShown(); else this.tellPage(slot);
    }
  }

  // ---- the Desk ----------------------------------------------------------------------------------------------------------

  loadDesk() {
    const s = this.state;
    if (s.ending || this.stopped) return;      // whoever asks, also after waiting for something
    s.deskTrying = true;
    if (this.due && this.due.told) { this.wipe().then(() => { if (!s.ending) this.loadDesk(); }); return; }
    s.deskFailed = s.signInFailed = false;
    s.retryAt = 0;
    const fresh = !this.desk;
    if (fresh) this.makeDesk();
    const wc = this.desk.webContents, go = () => { if (!wc.isDestroyed() && !s.ending && !this.stopped) wc.loadURL(this.config.desk).catch(() => {}); };
    if (fresh) wc.files.start(true).catch(() => this.log('download: files cannot be watched')).then(go); else go();
    this.layout();
  }

  makeDesk() {
    const { config, state: s } = this, given = Buffer.from(JSON.stringify({ desk: config.deskOrigin, chat: config.chat_site, version: 'v' + this.version })).toString('base64');
    const view = this.desk = new WebContentsView({ webPreferences: { session: this.session, sandbox: true, contextIsolation: true, nodeIntegration: false, nodeIntegrationInSubFrames: true, webSecurity: true, focusOnNavigation: false, plugins: true,
      backgroundThrottling: false, spellcheck: false, additionalArguments: ['--wc=' + given], disableBlinkFeatures: 'DocumentPictureInPictureAPI' } });
    const wc = view.webContents;
    wc.setWebRTCIPHandlingPolicy('disable_non_proxied_udp');
    wc.files = new Files(wc, {
      may: address => {
        if (!core.mayDownload(config, address)) { this.fileBlocked(); return false; }
        if (!this.requests.came(address, address)) { this.log('download: not begun, its person signed out'); return false; }
        return { turn: s.turn };
      },
      file: (f, asked) => { if (this.twice('answer', f.address)) return; if (asked.turn === s.turn) this.file(f); else this.log('download: stopped at the sign-out'); },
      failed: () => this.fileFailed(),
      // Without it files come by the longer way (lateFile). Only for a moment: a page's own crash ends it too.
      lost: () => { if (this.state.ending) return; this.log('download: files cannot be watched'); setTimeout(() => { if (!wc.isDestroyed()) wc.files.start().catch(() => {}); }, 1000); },
    });
    wc.on('before-input-event', (e, input) => this.onKey(wc, e, input, 'desk'));
    wc.on('will-frame-navigate', e => this.goes(wc, e, false));
    wc.on('will-redirect', e => this.goes(wc, e, true));
    wc.setWindowOpenHandler(d => { const click = this.takeClick(wc), from = wc.focusedFrame; setImmediate(() => this.newWindow(wc, from, d.url, click)); return { action: 'deny' }; });
    wc.on('will-attach-webview', e => e.preventDefault());
    wc.on('did-start-navigation', d => { if (d.isMainFrame && !d.isSameDocument) { this.navAt = up(); clearTimeout(this.settling); this.watch.goes(); this.coverAgain(); } });
    const stays = () => { this.watch.stays(); this.coverAgain(); };
    wc.on('did-stop-loading', () => { this.settle(); if (!wc.isLoadingMainFrame()) stays(); });
    wc.on('input-event', (e, input) => { if (/^(?:rawKeyDown|keyDown|mouseDown|touchStart|pointerDown)$/.test(input.type)) this.touched = true; });
    wc.on('did-navigate', (e, address, status) => { this.touched = false; this.passkeys = 0; s.deskReady = false; this.started(); this.moved(address); this.pageGone(); this.watch.stays(); this.status = status; });
    wc.on('did-frame-navigate', (e, address, code, text, main, process, frame) => {
      const f = !main && address === 'about:blank' && this.emptying.size ? webFrameMain.fromId(process, frame) : null;
      if (f) this.emptying.delete(f.frameTreeNodeId);
    });
    wc.on('did-navigate-in-page', (e, address, main) => { if (main) this.moved(address); });
    wc.on('did-finish-load', () => this.loaded(this.status, wc.getURL()));
    wc.on('did-fail-load', (e, code, text, address, main) => { if (main) { if (code === -3) { stays(); this.stayed(); } else { this.pageGone(); this.watch.stays(); this.loadFailed(code, address); } } });
    wc.on('page-title-updated', (e, title) => this.window.setTitle(title));
    wc.on('will-prevent-unload', e => { if (this.leaving || this.askLeave()) e.preventDefault(); });
    wc.on('render-process-gone', () => { this.pageGone(); this.log('page: its process ended by itself'); this.loadFailed(0, ''); });
    wc.on('unresponsive', () => { this.watch.slow(); this.coverAgain(); this.log('page: slow to answer'); });
    wc.on('context-menu', (e, p) => this.menu(wc, p));
    wc.on('zoom-changed', (e, way) => this.zoom(wc, way === 'in' ? 1 : -1));
    wc.on('found-in-page', (e, r) => { if (s.finding && s.finding.wc === wc) this.showPage('find', 'find', { code: r.matches ? `${r.activeMatchOrdinal}/${r.matches}` : '0/0' }); });
    wc.on('enter-html-full-screen', () => { this.full = view; this.layout(); });
    wc.on('leave-html-full-screen', () => { this.full = null; this.fit(); this.layout(); });
    wc.on('content-bounds-updated', e => e.preventDefault());
    wc.on('destroyed', () => { if (this.desk !== view || s.ending) return; this.desk = null; this.pageGone(); Object.assign(s, { deskLoaded: false, deskTrying: false, deskReady: false, retryAt: up() + 1000 }); this.refresh(); });
  }

  // The question the engine would ask when a page wants to stay; its answer is needed at once, so it is Windows' own box.
  askLeave() {
    const names = this.state.unsaved.join(', ') || this.config.name;
    return dialog.showMessageBoxSync(this.window, { type: 'none', title: this.config.name, message: `You have unsaved work in ${names}. If you close now, it will be lost.`, buttons: ['Keep working', 'Close anyway'], defaultId: 0, cancelId: 0, noLink: true }) === 1;
  }

  started() { this.state.unsaved = []; this.state.chatsGo = false; this.chats.clear(); this.requests.newPage(); if (this.outside) this.outside.hide(); this.closeFind(); }
  moved(address) {
    const s = this.state, a = core.parseAddress(address);
    const left = !!a && (a.origin !== this.config.deskOrigin || a.path === '/login' || a.path.startsWith('/login/')), signIn = core.atSignIn(this.config, address);
    const changed = left !== s.leftDesk || signIn !== s.signIn, leaves = left && !s.leftDesk;
    if (signIn !== s.signIn) { s.bluetooth = 'unknown'; s.bluetoothAt = 0; }
    s.leftDesk = left;
    s.signIn = signIn;
    // A session that ended elsewhere leaves the Desk without a word, or with one that comes too late.
    if (leaves && s.deskEver) this.signedOut(false); else if (changed) this.refresh();
    if (a && !core.isDeskPage(this.config, address)) this.leaves(false);
  }
  loaded(status, address) {
    const s = this.state;
    if (!core.parseAddress(address)) return;      // about:blank while we are stopped
    // The way in to the server is down: as good as no connection.
    if ([407, 502, 503, 504].includes(status)) return this.loadFailed(-status, '');
    if (!(status >= 100)) return;
    if (status === 200 && core.isDeskPage(this.config, address)) this.arrived();
    Object.assign(s, { deskTrying: false, deskLoaded: true, deskEver: true, deskFailed: false, retries: 0 });
    this.proxy.accepted();
    s.signInFailed = core.signInFailed(this.config, address, status);
    if (s.signInFailed) this.log('page: the sign-in failed, ' + status);
    this.refresh();
  }
  loadFailed(code, address) {
    const s = this.state;
    this.log(`page: did not load, ${code}${address ? ', ' + core.kindOf(this.config, address) : ''}`);
    s.deskTrying = s.deskLoaded = false;
    s.deskFailed = true;
    if (this.due && this.due.told) { this.due.since ??= this.navAt; this.settle(); }
    s.retryAt = up() + core.restartPause(1 + Math.min(s.retries++, 3)) * 1000;      // 2, 5, 15, then 30 seconds
    this.refresh();
  }
  stayed() { const s = this.state; if (s.deskLoaded) return; s.deskTrying = false; s.retryAt = up() + 30000; }      // unless what came instead loads

  // ---- where the pages may go --------------------------------------------------------------------------------------------

  // One click or key of the person opens at most one thing: a page's script could go on opening in the seconds after it.
  clicked(wc) { this.clicks.set(wc, { at: up(), used: false }); }
  takeClick(wc) { const c = this.clicks.get(wc); if (!c || c.used || up() - c.at > CLICK) return false; c.used = true; return true; }
  recentClick(wc) { const c = this.clicks.get(wc); return !!c && up() - c.at <= CLICK; }

  goes(wc, e, redirect) {
    const { config } = this, to = e.url, main = e.isMainFrame, now = main ? wc.getURL() : (e.frame && e.frame.url) || '';
    if (!redirect && this.deskRuns() && !this.leaving && to !== now && this.recentClick(wc) && this.linkTaken(e, to, now, main)) {
      e.preventDefault();
      const from = e.initiator || null;
      setImmediate(() => this.newWindow(wc, from, to, true));
      return;
    }
    const go = core.decide(config, { address: to, frame: !main, click: this.recentClick(wc), redirect });
    if (go === 'load') return;
    e.preventDefault();
    if (go === 'web' && this.takeClick(wc)) this.outsideLink(to); else this.log(`site: blocked in a ${main ? 'page' : 'frame'}, ${core.kindOf(config, to)}`);
  }
  // Not the steps of a sign-in, and not a frame inside an app, which may lead from one of our sites to another by itself.
  linkTaken(e, to, now, main) {
    if (!main) return !!e.frame && !!e.frame.parent && !e.frame.parent.parent && core.takenLink(this.config, to, now);
    if (!core.takenLink(this.config, to, null)) return false;
    const link = core.linkOf(this.config, to);
    // The Desk itself: a link of an app's leads nowhere, but the Desk may load itself again.
    return !(link && !link.path && (!e.initiator || !e.initiator.parent));
  }
  // Another website: never this PC's browser. The Desk says whether it is on the list, or asks the administrator (CONTRACT.md 16).
  outsideLink(address) {
    const a = core.parseAddress(address);
    this.log('site: a link to another website, for the Desk');
    if (a) this.tellDesk('web', { type: 'blocked', host: a.host });
  }

  newWindow(wc, frame, address, click) {
    const { config } = this;
    if (!address || address.startsWith('about:')) { this.log("window: a page's own window was refused"); return; }
    if (this.leaving) return;
    const go = core.decide(config, { address, click });
    if (go === 'web') return this.outsideLink(address);
    if (go !== 'load') { this.log('site: blocked in a new window, ' + core.kindOf(config, address)); return; }
    if (!this.deskRuns()) { if (this.desk) this.desk.webContents.loadURL(address).catch(() => {}); return; }      // at the sign-in: nothing is open that could be lost
    const link = core.linkOf(config, address);
    // A file somebody sent is a file while it is here; in the archive, or ended, its address is a page.
    if (link && !link.site && core.isReceived(link.path)) { this.lateFile([config.deskOrigin + link.path], '', wc, true, link); return; }
    if (link) { this.log('site: a link for the Desk, ' + core.kindOf(config, address)); if (link.path) this.tellDesk('open-link', link.site ? link : { path: link.path }); return; }
    // Nothing the Desk can show: a file, which goes into Drive.
    if (this.requests.closed) return;
    this.lateFile([address], '', wc, true);
  }

  // ---- files --------------------------------------------------------------------------------------------------------------

  // What the engine itself took for a download, or a new window's address: asked again, into memory. window: only when it is a file; link: what the Desk opens when it is none.
  async lateFile(chain, name, wc, window, link) {
    const { config, state: s } = this, turn = s.turn, address = chain[chain.length - 1];
    if (!chain.every(x => core.mayDownload(config, x))) return this.fileBlocked();
    if (this.requests.closed) return this.log('download: not begun, its person signed out');
    if (this.twice('late', address)) return;
    let f = null;
    if (address.startsWith('data:')) try { f = { bytes: Buffer.from(await (await fetch(address)).arrayBuffer()), address, headers: {} }; } catch { /* below */ }
    else f = await again(this.session, address, wc).catch(() => null);
    if (turn !== s.turn) return this.log('download: stopped at the sign-out');
    const page = f && window && !address.startsWith('blob:') && !isFileAnswer(f.headers) && !/^(?!text\/html|application\/xhtml)./i.test(f.headers['content-type'] || '');
    if (link && (!f || page)) { this.log('site: a link for the Desk, a file that is not here'); this.tellDesk('open-link', { path: link.path }); return; }
    if (!f) return this.fileFailed();
    if (!core.mayDownload(config, f.address)) return this.fileBlocked();
    if (page) return this.log('window: a page the Desk has no place for');
    this.file({ name: name ? core.fileName(name) : core.nameFrom(f.headers['content-disposition'], address), bytes: f.bytes, address: f.address.startsWith('blob:') ? core.originOf(f.address) + '/' : f.address });
  }
  // Alt and a click makes the engine ask twice, for a download and for a page. Two answers alone are two files: a page may ask for both.
  twice(way, address) {
    const before = this.asked;
    if (before && before.address === address && up() - before.at < 1000 && (way === 'late' || before.way === 'late')) return true;
    this.asked = { way, address, at: up() };
    return false;
  }
  file({ name, bytes, address }) {
    if (this.state.ending) return;
    if (core.reachesOut(name)) { this.log('download: blocked, a type that reaches out'); this.tellDesk('download', { name, blocked: true }); return; }
    this.log('download: given to the Desk');
    if (!this.deskRuns()) return this.fileFailed();
    this.tellDesk('download', { name, from: core.fromOf(address) }, bytes);
  }
  fileFailed() { this.note('failed'); this.log('download: did not finish'); }
  fileBlocked() { this.log('download: blocked, not from one of our sites'); this.note('blocked'); }
  note(code) { const s = this.state; if (s.ending || this.requests.closed) return; s.note = code; s.noteLeft = NOTE_SECONDS; this.refresh(); }

  // ---- keys, the menu of the right button, print, find and zoom ------------------------------------------------------------

  onKey(wc, e, input, from) {
    const k = core.keyOf(input), now = up();
    if (k.alt && k.key === 'F4') this.altF4 = now;
    if (input.key !== ' ' && input.key !== 'Alt') this.altSpace = -Infinity;
    if (input.type === 'keyUp') { if (this.taken.delete(input.code)) e.preventDefault(); return; }
    if (input.type !== 'keyDown') return;
    const holds = from === 'desk' && this.hold.holds(now), what = core.route(k);
    if (what !== 'desk' && what !== 'nothing' && (!holds || core.KeyHold.passes(input.key) || input.isComposing)) { this.taken.delete(input.code); return; }
    e.preventDefault();
    this.taken.add(input.code);
    if (what === 'desk') {
      const word = core.deskWord(k);
      // Held down it goes on through the apps or tabs; the command box and Home come once.
      const once = word === 'commands' || word === 'home';
      if ((from !== 'page' || word === 'home') && !(once && (input.isAutoRepeat || (word === 'commands' && now - this.altSpace < 700)))) this.deskKey(word, from);
      if (word === 'commands') this.altSpace = now;
    } else if (holds && k.ctrl === k.alt) this.hold.type(input.key);
  }

  deskKey(word, from) {
    const slot = this.slots.page;
    // The page about Bluetooth lies over the sign-in: Home goes back to the start of it.
    if (word === 'home' && slot && slot.page === 'no-bluetooth') { this.loadDesk(); return; }
    if (!this.deskInFront()) return;
    if (!this.deskRuns()) { if (word === 'home') this.loadDesk(); return; }
    if (this.outside.shown && word.startsWith('tab-')) { this.outside.step(word === 'tab-next' ? 1 : -1); this.webPage(); this.focus(); return; }
    // From an outside website the Desk takes the keyboard first; what is in front, the Desk decides.
    const web = from !== 'desk' || this.outside.shown, tell = () => {
      const number = this.hold.start(word, up());
      if (number) this.tellDesk('hold', { n: String(number), box: this.hold.box, key: word }); else this.tellDesk('key', word);
    };
    if (web) { this.desk.webContents.focus(); setTimeout(tell, 30); } else tell();
  }
  askHeld(text) { this.tellDesk('hold', { n: String(this.hold.number), box: this.hold.box, text }); }

  engineKey(wc, frame, k) {
    const ours = this.desk && wc === this.desk.webContents, web = this.outside && this.outside.has(wc);
    if (!ours && !web) return;
    const what = core.route(k);
    if (what === 'print' && ours && frame) frame.executeJavaScript('window.print()').catch(() => {});
    if (what === 'find') { this.state.finding = { wc, text: '' }; this.showPage('find', 'find', { code: '' }); this.slots.find.view.webContents.focus(); }
    if (what === 'zoom-in') this.zoom(wc, 1);
    if (what === 'zoom-out') this.zoom(wc, -1);
    if (what === 'zoom-usual') wc.zoomLevel = 0;
  }
  zoom(wc, by) { wc.zoomLevel = Math.max(-3, Math.min(5, wc.zoomLevel + by * 0.5)); }
  find(name, text) {
    const f = this.state.finding;
    if (!f || f.wc.isDestroyed()) return this.closeFind();
    if (!text) { f.wc.stopFindInPage('clearSelection'); f.text = ''; return; }
    const same = text === f.text;
    f.text = text;
    f.wc.findInPage(text, { forward: name !== 'find_before', findNext: !same });
  }
  closeFind() { const f = this.state.finding; if (!f) return; this.state.finding = null; if (!f.wc.isDestroyed()) f.wc.stopFindInPage('keepSelection'); this.hidePage('find'); this.focus(); }

  // The engine has no menu of its own; Windows' usual words.
  menu(wc, p) {
    const line = { type: 'separator' }, f = p.editFlags, list = [];
    if (p.isEditable) list.push({ role: 'undo', enabled: f.canUndo }, { role: 'redo', enabled: f.canRedo }, line, { role: 'cut', enabled: f.canCut });
    if (p.isEditable || p.selectionText.trim()) list.push({ role: 'copy', enabled: f.canCopy });
    if (p.isEditable) list.push({ role: 'paste', enabled: f.canPaste }, line, { role: 'selectAll', enabled: f.canSelectAll });
    if (p.linkURL && core.parseAddress(p.linkURL)) list.push(line, { label: 'Copy link address', click: () => clipboard.writeText(p.linkURL) });
    if (p.mediaType === 'image' && p.hasImageContents) list.push(line, { label: 'Copy image', click: () => wc.copyImageAt(p.x, p.y) });
    while (list[0] === line) list.shift();
    if (list.length) Menu.buildFromTemplate(list).popup({ window: this.window });
  }

  // ---- calls -------------------------------------------------------------------------------------------------------------

  giveCalls(frame) {
    const { chatsGo, calls } = this.state;
    if (chatsGo || frame.isDestroyed() || frame.origin !== this.config.chat_site) return;
    frame.send('wc-calls', calls.port, calls.password);
  }
  chatFrames() {
    if (!lives(this.desk)) return [];
    return this.desk.webContents.mainFrame.framesInSubtree.filter(f => f.parent && (this.chats.has(f) || core.isChat(this.config, f.url) || f.origin === this.config.chat_site));
  }
  // After every kind of sign-out nothing of Chat lives on: it would call again by itself, or use the camera, in the time of the next
  // person. Only Chat's frame is emptied: the Desk still has things to do.
  endChats() {
    const s = this.state;
    s.chatsEnd = up() + 5000;
    if (!this.config.chat_site || !this.desk) return;
    s.chatsGo = true;
    if (this.checks.holdChat) { setTimeout(() => this.emptyChats(), this.checks.holdChat * 1000); return; }      // as if this PC were very slow
    this.emptyChats();
  }
  emptyChats() {
    if (this.state.ending) return;
    // The address alone says nothing: a page of Chat's can stand at about:blank too. What counts is that a new one came there.
    const frames = this.chatFrames();
    this.emptying = new Set(frames.map(f => f.frameTreeNodeId));
    for (const f of frames) f.executeJavaScript('location.replace("about:blank")').catch(() => {});
    setTimeout(() => this.chatsEnded(0), 2000);
  }
  chatsEnded(turn) {
    const s = this.state;
    if (s.ending || !this.desk || s.leftDesk || this.stopped) return;
    if (!this.chatFrames().some(f => f.url !== 'about:blank' || this.emptying.has(f.frameTreeNodeId))) { s.chatsGo = false; return; }
    // The Desk may be on its way to the server's own sign-out: that comes first, for a while.
    if (this.desk.webContents.isLoading() && turn < 4) { s.chatsEnd = up() + 5000; setTimeout(() => this.chatsEnded(turn + 1), 2000); return; }
    this.log('calls: Chat did not go, so the Desk loads again');
    s.chatsEnd = up() + 5000;
    s.deskLoaded = false;
    this.loadDesk();
    this.refresh();
  }

  // What to share is the person's pick, each time. Our own window is not among them.
  async pickScreen(answer) {
    this.cancelPick();
    const own = this.window.getMediaSourceId(), pick = this.state.picking = { answer, items: [], sources: [] };
    let sources = [];
    try { sources = await desktopCapturer.getSources({ types: ['screen', 'window'], thumbnailSize: { width: 320, height: 180 } }); } catch { /* nothing to pick */ }
    if (this.state.picking !== pick) return;
    const isScreen = x => x.id.startsWith('screen:');      // the engine gives them in any order: screens first
    pick.sources = sources.sort((a, b) => isScreen(b) - isScreen(a)).filter(x => x.id.split(':')[1] !== own.split(':')[1] || isScreen(x)).slice(0, 60);
    if (!pick.sources.length) return this.cancelPick();
    pick.items = pick.sources.map((x, i) => ({ id: String(i), title: x.name, picture: x.thumbnail.isEmpty() ? '' : x.thumbnail.toDataURL() }));
    this.refresh();
  }
  picked(id) { const p = this.state.picking, source = p && p.sources[Number(id)]; if (!source) return; this.state.picking = null; p.answer({ video: source }); this.refresh(); }
  cancelPick() { const p = this.state.picking; if (!p) return; this.state.picking = null; try { p.answer(null); } catch { /* the page has gone */ } this.refresh(); }

  // ---- the node ------------------------------------------------------------------------------------------------------------

  startNode() {
    const s = this.state;
    if (!this.node) this.node = new Node({ config: this.config, program: path.join(this.folder, 'wc-node.exe'), stateDir: path.join(this.data, 'node'), deviceName: os.hostname(), downloadsDir: app.getPath('downloads'), events: {
      log: t => this.log(t),
      ports: async p => {
        s.helper = p && p.helper ? { base: 'http://127.0.0.1:' + p.helper, token: p.token } : null;
        s.calls = p && this.config.call_server && p.calls ? { port: p.calls, password: p.callPassword } : { port: 0, password: '' };
        this.tellDesk('helper', s.helper);
        for (const f of this.chatFrames()) this.giveCalls(f);
        await this.useProxy(p ? p.proxy : 0, p ? p.password : '');
        if (s.open && s.connected && !s.deskLoaded && !s.deskTrying && !this.stopped) this.loadDesk();
      },
      says: line => this.nodeSaid(line),
      ended: seconds => {
        if (s.ending) return;
        s.connected = false;
        if (this.question.open || s.on) this.tellDesk('support', { type: 'ended', reason: 'lost' });
        this.question.clear();
        s.on = null;
        if (!s.lostAt) s.lostAt = up();
        this.refresh();
        setTimeout(() => { if (!s.ending) this.startNode(); }, seconds * 1000);
      },
    } });
    this.node.start();
    this.sayWindow();
  }

  nodeSaid(line) {
    const s = this.state;
    if (line.t === 'state') {
      this.log(`node: ${line.state}${line.state !== 'needs_approval' && /^[a-z_]{1,40}$/.test(line.code) ? ' ' + line.code : ''}`);
      s.needsApproval = line.state === 'needs_approval';
      s.code = s.needsApproval ? line.code : '';
      s.connected = line.state === 'connected';
      if (s.connected) s.lostAt = s.retryAt = 0; else if (!s.lostAt) s.lostAt = up();
      if (s.connected && s.open && !s.deskLoaded && !s.deskTrying && !this.stopped) this.loadDesk();
    } else if (line.t === 'support_ask') {
      if (!this.question.open && !s.on) { this.question.ask(line.id, line.name); if (this.away) this.bring(); }
    } else if (line.t === 'support_started') {
      if (this.question.id === line.id) this.question.clear();
      // The page left between the yes and now: a view that nobody covers does not begin.
      this.allowed = '';
      if (this.tooLate !== line.id) this.watch.begins();
      s.on = { id: line.id, name: line.name, covered: true };      // a view starts covered
      this.covers = { seq: 0, desk: null, place: `${this.deskTop} ${this.overDesk()}`, waiting: new Map() };
      s.barSaid = false;
      this.tellDesk('support', { type: 'state', state: 'allowed', helper: line.name });
    } else if (line.t === 'support_ended') {
      if (this.opened === line.id) this.opened = '';
      if (this.allowed === line.id) this.allowed = '';
      const ours = this.question.id === line.id || (s.on && s.on.id === line.id);
      if (this.question.id === line.id) this.question.clear();
      if (s.on && s.on.id === line.id) s.on = null;
      if (ours || (!this.question.open && !s.on)) this.tellDesk('support', { type: 'ended', reason: line.reason });
    } else if (line.t === 'support_cover_ok') {
      const seq = this.covers.waiting.get(line.seq);
      this.covers.waiting.delete(line.seq);
      if (seq !== undefined) this.tellDesk('cover', { seq, ok: true });
      return;
    }
    this.refresh();
    this.sayBar();
  }

  // ---- once a second -------------------------------------------------------------------------------------------------------

  tick() {
    const s = this.state, now = up();
    if (s.ending) return;
    if (this.away && !this.tray) this.trayShown(true);
    if (s.noteLeft && !this.away && !--s.noteLeft) this.refresh();      // it waits for a person who is away
    if (!this.configured) return;
    this.offline.check(now, this.config.offline_hours);
    this.watchDesk();
    if (now >= s.filesAt || (s.pauseWaits && (!s.unsaved.length || this.pauseWait.over(now)))) { s.filesAt = now + 15 * MINUTE; this.readUpdateFiles(); }
    if (!s.checkAt) s.checkAt = now + 2 * MINUTE;
    if (now >= s.checkAt) {
      s.checkAt = now + 240 * MINUTE;
      if (fs.existsSync(this.updater)) win.runQuietly(this.updater, ['check'], code => { this.log('update: looked, ' + code); this.readUpdateFiles(); });
    }
    const may = !this.config.hasNode || (s.connected && s.open);
    if (may && !this.stopped && !s.deskLoaded && !s.deskTrying && now >= s.retryAt) this.loadDesk();
    if (s.signIn && !this.away && !s.bluetoothAsked && now >= s.bluetoothAt) {
      s.bluetoothAsked = true;
      (this.checks.bluetooth || win.bluetooth)().then(found => {
        s.bluetoothAsked = false;
        s.bluetoothAt = up() + (found === 'on' ? 10000 : 3000);
        if (s.signIn && s.bluetooth !== found) { s.bluetooth = found; this.refresh(); }
      });
    }
    if (s.deskFailed || s.lostAt) this.refresh();      // the copy may have become too old, or the wait is over
  }

  // ---- updates, and the end --------------------------------------------------------------------------------------------------

  get updater() { return path.join(this.folder, 'update.exe'); }
  file_(name) { return win.readWhole(path.join(this.root, name), 4096); }

  readUpdateFiles() {
    const s = this.state;
    if (s.ending) return;
    const old = this.file_('too-old.json'), pause = fs.existsSync(path.join(this.root, 'paused.json')), tooOld = !!old && core.isTooOld(old, this.version, win.today()), version = core.readyVersion(this.file_('update-ready.json') || '', this.version);
    if (version !== s.ready) { s.ready = version; if (version) this.tellDesk('update', { version }); }
    // A pause that comes in the middle of the work asks about what is not saved first, and again at every look at the files. After 30
    // minutes it comes all the same, and what is not saved is lost (PauseWait).
    const now = up();
    s.pauseWaits = this.pauseWait.waits(pause && !s.paused, s.unsaved.length > 0 && !s.tooOld, now);
    if (pause && !s.paused && !s.pauseWaits && s.unsaved.length) this.log('update: the pause waited long enough for unsaved work');
    if (!pause) s.pauseAt = 0; else if (s.pauseWaits && !s.pauseAt) s.pauseAt = Date.now() + this.pauseWait.left(now) * 1000;
    const paused = pause && !s.pauseWaits;
    if (s.pauseWaits && !s.asking) {
      this.log('update: the pause waits for unsaved work');
      s.asking = s.forPause = true;
      this.refresh();
      this.bring();
    } else if (!pause && s.forPause) { s.asking = s.forPause = false; this.refresh(); }
    if (tooOld === s.tooOld && paused === s.paused) return this.applyWhilePaused();
    if (tooOld !== s.tooOld) this.log(tooOld ? 'update: this version is too old' : 'update: this version may go on');
    if (paused !== s.paused) this.log(paused ? 'update: paused' : 'update: no longer paused');
    const stopped = this.stopped;
    s.tooOld = tooOld;
    s.paused = paused;
    if (this.stopped && !stopped) this.stop();
    if (!this.stopped) s.retryAt = 0;      // tick brings the Desk back
    this.refresh();
    this.applyWhilePaused();
  }

  get pauseFile() { return path.join(this.data, 'pause.json'); }
  // Nobody has work open on the page "paused". A list without a pause ends it too, without a restart (readUpdateFiles).
  applyWhilePaused() {
    const s = this.state;
    if (!s.paused || !s.ready || s.ending) return;
    const tried = core.pauseTry.read(win.readWhole(this.pauseFile, 4096) || ''), good = core.lastGood(this.file_('update-status.json') || '');
    if (tried && tried.good === good) return;
    if (!win.writeWhole(this.pauseFile, core.pauseTry.write({ good, until: this.away ? String(Math.floor(Date.now() / 1000) + core.STARTS_AWAY_SECONDS) : '' }))) { this.log('update: the try could not be kept, so there is none'); return; }
    this.log('update: installs while paused');
    this.apply(() => { this.log('update: did not work'); this.forgetAway(); });
  }
  // It says no within a moment (nothing ready, a damaged file); otherwise it is waiting for us to end.
  apply(failed) {
    let over = false;
    win.runQuietly(this.updater, ['apply'], () => { over = true; if (!this.state.ending) failed(); });
    setTimeout(() => { if (!over) this.end(); }, 2000);
  }
  // The next start is a person's own, or the window came to the front.
  forgetAway() { const t = core.pauseTry.read(win.readWhole(this.pauseFile, 4096) || ''); if (t && t.until) win.writeWhole(this.pauseFile, core.pauseTry.write({ good: t.good, until: '' })); }

  // Nothing of the sites runs on: not even the Desk under our page.
  stop() {
    const s = this.state;
    Object.assign(s, { asking: false, forPause: false, pauseWaits: false, unsaved: [], deskLoaded: false, deskTrying: false, deskReady: false });
    this.cancelPick();
    this.closeFind();
    if (this.outside) this.outside.wipe();
    if (lives(this.desk)) this.desk.webContents.loadURL('about:blank').catch(() => {});
  }

  // Gets the update if need be, then lets the updater switch: it waits for this program to end and starts the new one.
  update(ready) {
    const s = this.state;
    if (s.updateState === 'working' && !ready) return;
    s.updateState = 'working';
    this.refresh();
    const failed = () => { this.log('update: did not work'); s.updateState = 'failed'; this.refresh(); };
    if (ready) return this.apply(failed);
    win.runQuietly(this.updater, ['check'], () => { this.readUpdateFiles(); if (s.ready) this.update(true); else failed(); });
  }

  quit(ask, update) {
    const s = this.state;
    if (s.ending) return;
    this.forgetAway();
    s.thenUpdate = update;
    if (ask && s.unsaved.length) { s.asking = true; s.forPause = false; this.refresh(); this.bring(); return; }
    if (update) this.update(true); else this.end();
  }

  // now: Windows does not wait for what comes later.
  async end(now) {
    const s = this.state;
    if (s.ending) return;
    this.pageGone();
    s.ending = true;
    this.log('window: ends');
    clearInterval(this.timer);
    const late = setTimeout(() => { this.log('window: the engine took too long to end'); app.exit(0); }, 8000);
    this.offline.clear();
    this.trayShown(false);
    this.window.hide();
    if (now) this.emptyDrop();
    try { if (this.session) this.session.flushStorageData(); await Promise.allSettled([this.session && this.session.cookies.flushStore(), this.node && this.node.stop()]); } catch { /* it ends all the same */ }
    if (this.outside) this.outside.filter.stop();
    this.emptyDrop();
    clearTimeout(late);
    this.log('end');
    app.exit(0);
  }
}

module.exports = { App };
