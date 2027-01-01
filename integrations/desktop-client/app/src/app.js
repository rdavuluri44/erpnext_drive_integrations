// The window and everything in it: the Desk, our own pages over it, the outside websites below the Desk's bar, the icon beside the
// clock, updates and the end. The rules are in core.js; here is only what Electron and Windows are asked to do.
'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { webFrameMain, app, BaseWindow, BrowserWindow, WebContentsView, Menu, Tray, clipboard, desktopCapturer, dialog, ipcMain, nativeTheme, powerMonitor, screen, session, shell } = require('electron');
const core = require('./core.js');
const { Boxes } = require('./boxes.js');
const colours = require('./colours.js');
const { isFileAnswer } = require('./web.js');
const { Files, again } = require('./files.js');
const { Hangs, processes, stands } = require('./faults.js');
const { Node } = require('./node.js');
const { Outside } = require('./outside.js');
const { Phone } = require('./phone.js');
const { Reports, words, drawGrey, PICTURE, SIDE } = require('./report.js');
const { Rights } = require('./rights.js');
const { Silent } = require('./silent.js');
const win = require('./win.js');

const CLEARS = 10000;      // the engine's time for all of a wipe
const SLOW = 3000;      // a part that ends later than this is named in the log
const COPIES = '/api/method/erpnext_drive_integrations.thinclient_sessions.desktop_client_api.settings', COPIES_AGAIN = 10;      // minutes
const LEAVES = 2000, UNLOADS = 800;      // a page's time to give way before a wipe; the engine ends what is left of it 500 ms after the next one is there
const EMPTY = -379;      // the engine's code for an answer of 400 or more without a page in it
const REFUSALS = 5;      // answers with an error to a sign-out; after them the server is not asked any more
const SETTLED = 3000;      // milliseconds a page of a sign-out or a sign-in has been there: nothing of the sign-out is on its way any more
const BAR = 44, FIND = 340, PHONE = [380, 260], NOTE_SECONDS = 20, MINUTE = 60000, CLICK = 5000;
const UPDATE_ANSWER = 60000; // milliseconds for the updater's yes or no: it may wait 30 seconds for another one, and it reads the whole version
const OVER_SLOW = 2000;      // milliseconds the Desk's page has to answer while it lies above a website
const BYE = 3000;      // milliseconds the Desk has to end full rights when the program ends
const IN_CALL = 3500;      // a page of Chat's says each second that a call runs
const { up } = win;
const lives = view => !!view && !!view.webContents && !view.webContents.isDestroyed();      // a closed view has none

// The repository's one grey rule (error_reports); tools/package.py puts both files beside this one.
const greyRule = () => {
  const beside = fs.existsSync(path.join(__dirname, 'grey.json')) ? __dirname : path.join(__dirname, '../../../../erpnext_drive_integrations/error_reports');
  return require(path.join(beside, 'grey.js'))(JSON.parse(fs.readFileSync(path.join(beside, 'grey.json'), 'utf8')));
};

class App {
  // start: {config or null, root, version, folder (the program's), pages (their folder), away, checks (the build machine's own)}
  constructor(start) {
    Object.assign(this, start);
    this.configured = !!start.config;
    this.config = start.config || { name: '', product: '', sites: [], hostNames: [], hosts: [], deskOrigin: '', desk: '', sign_in_site: '', chat_site: '', call_server: '', hasNode: false, offline_hours: 12 };
    this.data = path.join(this.root, 'data');
    this.drop = path.join(this.data, 'drop');
    this.logger = new win.Log(this.data, t => this.faults.line(t));
    this.faults.sign = sha => (this.node ? this.node.signFault(sha) : Promise.resolve(null));
    this.faults.boxed = () => this.boxes.open && !this.silent.shown;      // under our box about a silent Desk the page hangs, and not because of the box
    this.faults.mode = () => (this.holds && !this.due ? 'work' : 'none');
    this.reports = new Reports({ folder: path.join(this.data, 'reports'), now: Date.now, grey: greyRule(), version: this.version, name: (os.hostname().replace(/[^A-Za-z0-9-]/g, '').replace(/^-+/, '') || 'windows').slice(0, 63),
      who: () => this.reporter(), post: (call, body, who) => this.postReport(call, body, who), tell: event => this.tellDesk('report', event), log: t => this.log(t) });
    this.proxy = new core.ProxyRule(this.config.hostNames);
    this.hold = new core.KeyHold();
    this.switching = new core.Switching();
    this.escapes = new core.EscapeTwice();
    this.over = null;      // while the Desk lies above an outside website: {asked: when its page was asked whether it still answers}
    this.later = [];      // words for the Desk that wait until it has the keyboard, in their order
    this.callAt = this.yesAt = -Infinity;      // when a page last said a call runs; when the person last said that unsaved work may go
    this.requests = new core.FileRequests();
    this.question = new core.SupportQuestion();
    this.notices = new core.Notices();
    this.calls = new core.CallNotice();
    this.pcLocked = false;
    this.offline = new core.OfflineCopy();
    this.pauseWait = new core.PauseWait(this.checks.pauseWait);
    // pages of ours: name of the slot -> {view, page, state, ready}
    this.slots = {};
    this.taken = new Set();
    this.clicks = new WeakMap();
    this.state = { deskLoaded: false, deskTrying: false, deskEver: false, deskFailed: false, deskReady: false, takesKeys: false, leftDesk: false, signIn: false, signInFailed: false, bluetooth: 'unknown', bluetoothAt: 0, bluetoothAsked: false,
      retries: 0, retryAt: 0, lostAt: 0, needsApproval: false, code: '', connected: false, open: false, paused: false, tooOld: false, updateState: '', ready: '', pauseWaits: false, pauseAt: 0, asking: false, forPause: false, thenUpdate: false,
      unsaved: [], givenUp: [], filesAt: 0, checkAt: 0, helper: null, calls: { port: 0, password: '' }, chatsEnd: 0, chatsGo: false, noteLeft: 0, note: '', on: null, barSaid: false, noticeKind: '', callNotice: false, ending: false, picking: null, finding: null, bar: BAR, turn: 0 };
    this.chats = new Set();
    this.emptying = new Set();      // Chat's frames that have not become an empty page yet, after a sign-out
    this.altF4 = this.altSpace = -Infinity;
    this.covers = { seq: 0, desk: null, place: '', waiting: new Map() };
    this.deskTop = 0;
    this.watch = new core.DeskWatch();
    this.hangs = new Hangs({ pages: () => this.pagesInFront(), boxed: () => !this.window.isEnabled() && !this.silent.shown, box: open => this.boxOpen(open), hung: part => { this.log('page: slow to answer'); this.faults.slow(part); },
      ended: part => { this.log('page: ended by itself, one of its frames'); this.faults.gone(part, ''); this.leaveFrame(); }, back: () => this.log('page: answers again'), waits: part => this.faults.happened('box_waits', part) });
    this.boxes = new Boxes({ window: () => this.window, own: () => this.asks, log: t => this.log(t) });
    this.silent = new Silent({ now: up, log: t => this.log(t), there: () => this.deskRuns() && this.deskInFront() && !this.away && !this.state.ending, held: () => this.boxes.open,
      may: () => this.silent.app.there() && !this.passkeys && !this.pcLocked && this.window.isFocused(), load: () => this.loadAgain(),
      box: signal => this.askSilent(signal) });
    this.phone = new Phone({ config: this.config, now: up, log: t => this.log(t), session: () => this.session, send: m => { if (this.node) this.node.send(m); }, refresh: () => this.refresh(), passkeys: () => this.passkeys,
      pass: () => { if (lives(this.desk)) this.desk.webContents.send('wc-phone'); }, reload: () => { if (lives(this.desk)) this.desk.webContents.reload(); }, done: () => { this.state.deskLoaded = false; this.loadDesk(); this.refresh(); },
      near: () => this.state.signIn || this.state.leftDesk || !this.state.deskEver, there: () => this.state.signIn && !this.away && !this.pcLocked && !this.stopped && !this.pageNow()[0] });
    this.asks = null;       // the small window that asks it
    this.again = false;      // the person loads a Desk that hangs again: we end its process ourselves
    this.block = new core.CopyBlock();
    this.blocked = true;      // no program may copy our window from the screen; see copies()
    this.copiesAt = Infinity;
    this.opened = this.allowed = this.tooLate = '';      // the view that the Desk opened as a helper; the question that got a yes and has no view yet; one whose page left in between
    this.who = {};      // the ERP's sign-in and user when the Desk was there last: {sid, user}, only in memory
    this.wiping = null;
    this.incomplete = false;      // the last wipe did not finish: its mark stays
    this.touched = false;      // somebody has clicked or typed in this page
    this.passkeys = 0;      // questions for a passkey that are open
    this.due = null;      // after a sign-out, until what the person left is wiped: {told: a page said so, since: when the Desk was left}
    this.navAt = 0;
    // Which document the Desk's view shows; the one that was the first with a person in it since the last wipe, until it is accepted; and whether a page
    // of somebody else, or of nobody knows whom, was there and never got that far.
    this.page = this.first = 0;
    this.mixed = this.deskCame = this.empties = false;
    this.cookieAt = new Map();
    this.past = new Set();      // the ERP's sign-ins of those who have left, only in memory
    this.pasts = 0;             // Desk pages in a row that came with one
    this.pastAt = -1;           // when one of them came back last
    this.out = null;      // the sign-out that the server has not answered yet: {at, reached}
    this.failed = false;      // the engine's own page of an error is in the Desk's place
    this.leftAt = this.wipedTo = 0;      // when a person's page went away; and what was set before this went with the last wipe
    this.began = new Map();     // requests on their way, but not of a whole page: id -> when
    this.leftover = this.waits = false;      // cookies that the last wipe could not remove; the Desk waits for a wipe
    this.unfinished = false;      // the last wipe could not clear something else
    // This start could not delete what a sign-out left: the engine has to clear it before the Desk comes, and another start would not help.
    this.restarts = !this.stuck;
    if (this.stuck) this.due = { told: true, since: null, seen: false };
    this.veiled = false;      // the Desk's page may be the one of somebody who has left
  }
  log(text) { this.logger.write(text); }
  // Which part of ours a page is, for a fault report; '' for one that we end ourselves.
  partOf(wc) {
    const view = v => !!v && v.webContents === wc;
    if (view(this.desk)) return this.empties || this.again ? '' : this.state.signIn ? 'sign_in' : 'desk';
    if (this.rights && view(this.rights.view)) return 'rights';
    if (this.asks && !this.asks.isDestroyed() && this.asks.webContents === wc) return 'program';
    return Object.values(this.slots).some(s => view(s.view)) ? 'program' : 'browser';
  }

  // The pages in front, for the question whether they still answer: one for each process of their frames.
  pagesInFront() {
    const w = this.window;
    if (!w.isVisible() || w.isMinimized()) return [];
    const site = this.siteShown && this.deskInFront() && this.outside ? this.rights.front || this.outside.front : null, all = [];
    for (const view of [this.veiled ? null : this.desk, site]) {
      if (!lives(view) || view.webContents.isCrashed()) continue;
      const wc = view.webContents, part = this.partOf(wc), frames = () => { try { return wc.mainFrame.framesInSubtree; } catch { return []; } };      // the page itself may go meanwhile
      if (!part) continue;
      for (const p of processes(frames(), { part, chat: this.config.chat_site, alive: win.alive })) {
        all.push({ key: `${wc.id} ${p.id}`, part: p.part, ask: () => p.frames[0].executeJavaScript('0'),
          // The engine tells us of the end of a page's own process only (render-process-gone), not of a frame's.
          ended: () => !p.main && !win.alive(p.pid) && lives(view) && !wc.isCrashed() && stands(frames(), p.frames, win.alive) });
      }
    }
    return all;
  }
  // Whose box it is, for the log: a page's own message says it itself, a file or print window comes from the page that has the keyboard.
  boxFrom(frame) {
    const { front } = this;
    if (!frame && front !== this.desk) return 'local page';
    try { const f = frame || front.webContents.focusedFrame; return f && f.parent ? 'embedded page' : 'Desk'; } catch { return 'embedded page'; }
  }
  // Windows tells our window of a click that it does not get because a box is open (WM_SETCURSOR with HTERROR and the button). Heard only while one is.
  boxOpen(open) {
    if (open && !this.boxes.shown && !(this.front && this.siteHas(this.front.webContents))) this.log('box: open, ' + this.boxFrom());
    if (!open) { this.window.unhookWindowMessage(0x20); return; }
    this.window.hookWindowMessage(0x20, (w, l) => { if (l.readInt16LE(0) === -2 && [0x201, 0x204, 0x207].includes(l.readUInt16LE(2))) this.hangs.clicked(up()); });
  }

  // ---- the window ----------------------------------------------------------------------------------------------------

  async run() {
    const s = this.state;
    fs.mkdirSync(this.drop, { recursive: true });
    this.emptyDrop();
    const at = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).bounds;
    const w = this.window = new BaseWindow({ ...at, show: false, frame: false, title: this.config.name, backgroundColor: this.shades.canvas, resizable: true, maximizable: false, fullscreenable: true, roundedCorners: false, thickFrame: false });
    // Before anything is in it: a program that copies the screen gets no picture of this window.
    w.setContentProtection(true);
    // Alt+F4 does nothing; Close in the taskbar's menu puts the window away.
    w.on('close', e => { if (!s.ending) { e.preventDefault(); if (up() - this.altF4 > 1000) this.putAway(); } });
    // Alt+Space comes here and not as a key. Held down it comes again and again, the command box once.
    w.on('system-context-menu', e => {
      e.preventDefault();
      const again = up() - this.altSpace < 700;
      this.altSpace = up();
      const f = this.front, web = !!f && this.siteHas(f.webContents);
      this.taken.add('Space');      // its keyUp still comes, and no page hears it
      if (!again && f) this.deskKey('commands', web ? 'web' : f === this.desk ? 'desk' : 'page');
    });
    w.on('minimize', () => { this.awayChanged(true); this.markCover.rest(); if (this.outside) this.outside.look(); });
    w.on('restore', () => { this.fit(); this.awayChanged(false); });
    w.on('show', () => { if (!w.isMinimized() && !this.firstAt) this.awayChanged(false); });
    // With a box open the window takes no key: whatever gave it the front meant the box.
    w.on('focus', () => { if (this.boxes.open) { setImmediate(() => { if (!s.ending && w.isFocused()) this.boxes.front(); }); return; } if (this.nameMark) this.layout(); this.focus(); this.questionShown(); });
    // Ctrl may be let go where we hear nothing of it.
    w.on('blur', () => { this.question.hidden(); this.escapes.clear(); this.switched('cancel'); });
    // After a key that no page got, the engine keeps every release to itself until the next press: Ctrl's comes from the window's own messages (WM_KEYUP, WM_SYSKEYUP).
    for (const m of [0x101, 0x105]) w.hookWindowMessage(m, key => { if (key.readUInt32LE(0) === 0x11 && this.switched('ctrl-up')) this.regain(200); });
    // WM_ACTIVATE and WM_ENABLE: the last box over our window closes.
    w.hookWindowMessage(6, (how, before) => this.boxes.activated(how.readUInt16LE(0) !== 0, before.readBigUInt64LE(0) !== 0n));
    w.hookWindowMessage(0xA, on => { if (on.readUInt32LE(0) && !s.ending) { this.silent.freed(); this.boxes.closed(); } });
    w.on('resize', () => this.layout());
    w.on('move', () => { if (this.nameMark) this.layout(); });
    // The engine is gone the moment 'session-end' is answered; what has to be on the disk is asked for here.
    w.on('query-session-end', () => { if (!this.session) return; this.session.flushStorageData(); this.session.cookies.flushStore().catch(() => {}); });
    w.on('session-end', () => { this.log('window: Windows ends the session'); this.end(true); });
    screen.on('display-metrics-changed', () => this.fit());
    screen.on('display-removed', () => this.fit());
    nativeTheme.on('updated', () => this.paint());
    this.awayNow = null;
    this.markAgain = 0;
    this.markCover = new core.NameCover();
    this.markSaid = this.markDrawn = this.webCovered = false;
    await this.sessions();
    this.listen();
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

  // ---- the colours: the person's own while the Desk is there, else the default in the PC's light or dark --------------------

  // Nobody sees at the sign-in who was here before: nothing of it is kept, on the disk neither.
  get theme() { return this.personTheme || { colour: colours.DESK_DEFAULT, dark: nativeTheme.shouldUseDarkColors }; }
  get shades() { return colours.deskColours(this.theme.colour, this.theme.dark); }
  // null: the default again.
  dress(theme) { this.personTheme = theme && { colour: colours.known(theme.colour), dark: theme.dark }; this.paint(); }
  paint() {
    const theme = JSON.stringify(this.theme), c = this.shades;
    if (theme === this.painted || !this.window || this.window.isDestroyed()) return;
    this.painted = theme;
    this.window.setBackgroundColor(c.canvas);
    for (const [name, slot] of Object.entries(this.slots)) if (name !== 'mark' && lives(slot.view)) { this.ground(name, slot.view); slot.view.webContents.send('wc', 'look', theme); }
    this.deskGround();
  }
  // What a view shows until its page is drawn.
  ground(name, view) { view.setBackgroundColor(this.shades.canvas); }
  // Another page than the Desk's in its view, as the sign-in, may count on a white ground.
  // Clear for as long as a website is in front, not only once the Desk goes above it: the picture drawn with the old ground would be seen there for a moment.
  deskGround() {
    if (!lives(this.desk)) return;
    const colour = this.over || (this.siteShown && this.onDesk()) ? '#00000000' : !this.desk.webContents.getURL() || this.onDesk() ? this.shades.canvas : '#ffffff';
    if (this.desk.ground === colour) return;      // forgotten with each page: the next one's process has to hear it anew
    this.desk.ground = colour;
    this.desk.setBackgroundColor(colour);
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

  // From the top: support's strip, then the Desk or a page of ours; the outside websites from the Desk's bar down.
  layout() {
    const w = this.window;
    if (!w || w.isDestroyed() || w.isMinimized()) return;
    const [width, height] = w.getContentSize(), slots = this.slots, on = n => slots[n] && slots[n].page;
    if (height <= 0) return;
    if (this.over && !this.mayLift()) { this.lower(); return; }
    const put = (view, x, y, a, b) => { if (lives(view)) view.setBounds({ x, y, width: Math.max(0, a), height: Math.max(0, b) }); };
    const whole = this.full && !on('page') ? this.full : null;      // a video or a picture a page shows full screen: support's strip stays
    let top = 0, bottom = height;
    if (on('support')) { put(slots.support.view, 0, top, width, BAR); top += BAR; }
    if (on('note')) { bottom -= BAR; put(slots.note.view, 0, bottom, width, BAR); }
    put(this.desk, 0, top, width, (whole ? height : bottom) - top);
    if (lives(this.desk)) this.desk.setVisible(!this.veiled);
    this.deskTop = top;
    put(slots.page && slots.page.view, 0, top, width, bottom - top);
    const out = this.outside, rights = this.rights && this.rights.view, there = out && this.deskInFront() ? this.rights.front || out.front : null, shown = this.siteShown && this.deskInFront(), from = top + this.state.bar;
    this.placeMark(shown && !whole ? { from, height: bottom - from } : null);
    const covered = !!there && !this.markOver(), front = covered ? null : there;      // no website without the name over it
    const turned = covered !== this.webCovered;
    if (turned) { this.webCovered = covered; this.webPage(); }
    put(slots.web && slots.web.view, 0, from, width, front ? BAR : bottom - from);
    if (slots.web) slots.web.view.setVisible(shown && !this.rights.shown);
    put(slots.rights && slots.rights.view, 0, from, width, BAR);
    if (slots.rights) slots.rights.view.setVisible(shown && this.rights.shown);
    if (out) for (const v of rights ? [...out.views, rights] : out.views) { v.setVisible(v === front); if (v === front) put(v, 0, from + BAR, width, bottom - from - BAR); }
    if (slots.phone) put(slots.phone.view, Math.round(Math.max(0, width - PHONE[0]) / 2), top + Math.round(Math.max(0, bottom - top - PHONE[1]) / 2), Math.min(width, PHONE[0]), Math.min(bottom - top, PHONE[1]));
    if (slots.find) put(slots.find.view, width - FIND - 20, (front ? from + BAR : top) + 4, FIND, BAR);
    this.stack(front, whole);
    if (turned && shown) this.focus();      // only now: a view that is not to be seen yet takes no keyboard
    this.coverAgain();
  }

  // The name and the time over the outside websites (CONTRACT.md 16). A view above them would take every click, and only a window can let them
  // through: so it is a window of its own over ours, which no mouse, no key and no page reaches. It is not part of what a page prints.
  placeMark(area) {
    const has = this.markWindow && !this.markWindow.isDestroyed();
    if (!this.nameMark || !area || area.height <= 0) { if (has && this.markWindow.isVisible()) this.markWindow.hide(); return; }
    if (!has || !lives(this.slots.mark && this.slots.mark.view)) {
      if (this.markMaking || up() < this.markAgain) return;      // it is being made; or it could not be, a moment ago
      this.markMaking = true;
      try { this.makeMark(); this.markFailed = false; } catch (e) { this.markAgain = up() + 1000; if (!this.markFailed) this.log('window: the name has no window, ' + (e && e.name)); this.markFailed = true; return; } finally { this.markMaking = false; }
    }
    const m = this.markWindow, at = this.window.getContentBounds(), b = { x: at.x, y: at.y + area.from, width: at.width, height: area.height }, now = m.getBounds();
    if (Object.keys(b).some(k => b[k] !== now[k])) m.setBounds(b);
    this.slots.mark.view.setBounds({ x: 0, y: 0, width: b.width, height: b.height });
    // Windows may put a window that appears above the program in front: so it appears only while ours has the keyboard. The next 'focus' comes here again.
    if (!m.isVisible() && this.window.isFocused()) { m.showInactive(); if (!this.window.isFocused()) m.hide(); }
  }
  markOver() {
    const m = this.markWindow, drawn = this.markDrawn && !!m && !m.isDestroyed() && m.isVisible();
    const said = this.markCover.look(up(), { said: this.markSaid, wanted: !!this.nameMark, drawn, ours: this.window.isFocused() });
    if (said === 'silent') this.log('web: the Desk did not say in time whose name stands over a website; it is shown without');
    if (said === 'missing') this.log('window: the name could not be shown over a website; it is shown without');
    return !!said;
  }
  makeMark() {
    if (this.markWindow && !this.markWindow.isDestroyed()) this.markWindow.destroy();
    if (this.slots.mark && !lives(this.slots.mark.view)) { delete this.slots.mark; this.markDrawn = false; }      // one that lives has its line still, and does not say so again
    const m = this.markWindow = new BaseWindow({ parent: this.window, show: false, frame: false, transparent: true, backgroundColor: '#00000000', focusable: false, resizable: false, movable: false, minimizable: false, maximizable: false, fullscreenable: false,
      skipTaskbar: true, hasShadow: false, roundedCorners: false, thickFrame: false });
    m.setIgnoreMouseEvents(true);
    m.setContentProtection(this.blocked);
    this.markNow();
    const { view } = this.slots.mark;
    view.setBackgroundColor('#00000000');
    m.contentView.addChildView(view);
  }
  // The server's time when the Desk said it, and what Windows has counted since: never the PC's clock.
  markNow() {
    const n = this.nameMark;
    if (n) this.showPage('mark', 'mark', { name: core.nameText(n.name, n.now * 1000 + up() - n.at), strength: n.strength }); else { this.markDrawn = false; this.hidePage('mark'); }
  }

  // The Desk above the website in front, with a clear ground: for its popups (CONTRACT.md 16). The website stays drawn below and gets no key and no click.
  mayLift() { const s = this.state; return this.deskRuns() && this.deskInFront() && !!this.outside && this.outside.shown && !this.pageNow()[0] && !this.question.open && !s.on && !this.full && !this.stopped && !s.ending && !this.window.isMinimized() && this.window.isVisible(); }
  lift() {
    if (!this.mayLift()) return 'not_now';
    if (!this.over) { this.closeFind(); this.over = { asked: null }; this.outside.look(); }
    this.deskGround();
    this.layout();
    this.focus();
    return '';
  }
  // quiet: the Desk said so itself.
  lower(quiet) {
    if (!this.over) return;
    this.over = null;
    this.deskGround();
    this.layout();
    this.focus();
    if (!quiet) this.tellDesk('web', { type: 'over', on: false });
  }
  watchOver(now) {
    const { over } = this;
    if (!over) return;
    if (over.asked === null) { over.asked = now; this.desk.webContents.executeJavaScript('0').then(() => { over.asked = null; }, () => {}); }
    else if (now - over.asked >= OVER_SLOW) { this.log('web: the Desk did not answer, so the website is in front again'); this.lower(); }
  }

  // Lowest first. Support's strip is above everything a page can draw.
  stack(front, whole) {
    const s = this.slots, order = [!this.over && this.desk, s.web && s.web.view, s.rights && s.rights.view, front, this.over && this.desk, s.phone && s.phone.view, s.page && s.page.view, s.find && s.find.view, s.note && s.note.view, s.support && s.support.view].filter(Boolean);
    if (whole) { order.splice(order.indexOf(whole), 1); order.splice(order.length - (s.support ? 1 : 0), 0, whole); }
    const now = this.window.contentView.children.filter(v => order.includes(v));
    if (now.length === order.length && now.every((v, i) => v === order[i])) return;
    for (const v of order) this.window.contentView.addChildView(v);
  }
  removeView(view) { if (this.full === view) this.full = null; if (!this.window.isDestroyed()) { this.window.contentView.removeChildView(view); this.keyboard(); } }

  get front() {
    const s = this.slots;
    if (s.page && s.page.page) return s.page.view;
    if (this.over) return this.desk;
    if (s.phone && s.phone.page && this.phone.types) return s.phone.view;
    if (this.rights && this.rights.shown && this.deskInFront()) return (!this.webCovered && this.rights.front) || (this.slots.rights && this.slots.rights.view) || this.desk;
    return (this.outside && this.deskInFront() && this.outside.shown && ((!this.webCovered && this.outside.front) || (s.web && s.web.view))) || this.desk;
  }
  focus() { const v = this.front; if (lives(v) && this.window.isFocused()) v.webContents.focus(); }
  // A page that had the keyboard has gone: the one in front gets it, unless another of our pages has it.
  keyboard() { setImmediate(() => { if (!this.state.ending && !this.window.isDestroyed() && !this.window.contentView.children.some(v => lives(v) && v.webContents.isFocused())) this.focus(); }); }
  // The process of an embedded page has ended. With the keyboard in it, no key came to anybody until somebody clicked: the page around it takes it back.
  leaveFrame() {
    const v = this.front;
    if (!lives(v) || !this.window.isFocused() || this.boxes.open) return;
    const wc = v.webContents;
    try { const f = wc.focusedFrame; if (f && win.alive(f.osProcessId)) return; } catch { /* that one is it */ }
    wc.mainFrame.executeJavaScript("(() => { const a = document.activeElement; if (a && a.tagName === 'IFRAME') a.blur(); window.focus(); })()").catch(() => {});
    wc.focus();
  }
  putAway() { if (!this.state.ending) this.window.minimize(); }
  bring() {
    if (this.state.ending) return;
    const w = this.window;
    if (this.boxes.open) { this.boxes.bring(); return; }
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
    if (this.phone.shows) this.refresh();
    s.barSaid = false;      // the node starts anew at each of these
    if (away) { this.silent.clear(); this.question.hidden(); this.cancelPick(); this.escapes.clear(); this.lower(); return; }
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
  // Not known counts as locked.
  locked() { if (this.pcLocked) return true; try { return !['active', 'idle'].includes(powerMonitor.getSystemIdleState(60)); } catch { return true; } }
  lookAtCall() {
    const s = this.state, what = s.ending ? '' : this.calls.look(up(), this.away && !!this.tray, this.locked());
    if (what === 'show') {
      s.noticeKind = 'call';
      s.callNotice = true;      // another notice may come after it, and this one is still there then
      this.tray.displayBalloon({ iconType: 'none', title: '', content: this.calls.text, noSound: false, respectQuietTime: true });
      this.log('notice: call');
    } else if (what === 'take' && s.callNotice) {
      s.callNotice = false;
      if (s.noticeKind === 'call') s.noticeKind = '';
      if (this.tray) { this.tray.removeBalloon(); this.log('notice: call, taken away'); }
      if (s.noticeKind === 'signin' && !this.stopped) this.notice('signin');      // it came after the call's and went with it, and is for whoever comes
    }
  }
  // The Desk's page went: nobody tells us any more when the call is over, and a click could not open it. A Desk that comes again tells a call that still rings.
  callGone() { this.calls.set(null); this.lookAtCall(); }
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
      if (body && file.endsWith('.html')) body = colours.themed(body.toString('utf8'), this.theme);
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
    s.cookies.on('changed', (e, cookie, cause, removed) => { if (!removed && cookie.name === 'sid' && this.past.has(cookie.value)) { this.pastAt = up(); this.cookiesOut().catch(() => {}); } });
    // However it goes, by a sign-out or by a site that clears its things, it comes back. Our own setting of it is an "overwrite".
    s.cookies.on('changed', (e, cookie, cause, removed) => { if (removed && cookie.name === core.CLIENT_COOKIE && cause !== 'overwrite') this.nameUs(); });
    // The second lock on where a page goes: the first (will-frame-navigate) says no before the page is left.
    s.webRequest.onBeforeRequest((d, answer) => {
      if (d.resourceType !== 'mainFrame' && !this.began.has(d.id)) this.began.set(d.id, this.goesOn(d.url) ? -1 : up());
      if (d.resourceType !== 'mainFrame' && d.resourceType !== 'subFrame') return answer({});
      const ok = core.decide(config, { address: d.url, frame: d.resourceType === 'subFrame' }) === 'load';
      if (ok) this.requests.asked(d.url); else this.log('site: a page load was refused, ' + core.kindOf(config, d.url));
      answer({ cancel: !ok });
    });
    s.webRequest.onErrorOccurred(d => { this.began.delete(d.id); this.requests.failed(d.url, d.url); });
    s.webRequest.onCompleted(d => { this.began.delete(d.id); });
    // A late answer to somebody who has left sets no cookie any more.
    s.webRequest.onHeadersReceived((d, answer) => {
      if (d.resourceType === 'mainFrame') this.answered = d.statusCode;
      const names = this.began.get(d.id) < this.leftAt ? Object.keys(d.responseHeaders || {}).filter(k => k.toLowerCase() === 'set-cookie') : [];
      if (!names.length) return answer({});
      const responseHeaders = { ...d.responseHeaders };
      for (const k of names) delete responseHeaders[k];
      answer({ responseHeaders });
    });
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
      if (q.frame && core.mayCapture(config, q.frame.origin, ['screen']) === 'pick') this.pickScreen(answer, q.frame.frameToken);
      else { this.log('permission: screen refused'); answer(null); }
    });
    s.on('will-download', (e, item, wc) => { e.preventDefault(); this.emptyDrop(); this.lateFile(item.getURLChain(), item.getFilename(), wc); });

    this.outside = new Outside({
      config, log: t => this.log(t), ownLink: a => this.ownLink(a), ground: () => this.shades.canvas, layout: () => this.webChanged(), tell: (event, bytes) => this.tellDesk('web', event, bytes), removeView: v => this.removeView(v),
      onKey: (wc, e, input) => this.onKey(wc, e, input, 'web'), window: () => this.window, calm: () => !this.webCovered && !this.boxes.open && !this.over && this.window.isVisible() && !this.window.isMinimized() && this.deskInFront() && !this.pageNow()[0] && !this.question.open && !this.stopped && !s.ending, emptyDrop: () => this.emptyDrop(), filter: this.checks.filter, fit: () => { this.fit(); this.layout(); },
    }, { never: path.join(__dirname, 'web_never.json'), dropFolder: this.drop });
    await this.outside.start();
    this.rights = new Rights({
      config, now: up, log: t => this.log(t), ground: () => this.shades.canvas, dropFolder: this.drop, layout: () => { this.fit(); this.layout(); }, removeView: v => this.removeView(v), onKey: (wc, e, input) => this.onKey(wc, e, input, 'web'),
      tell: event => this.tellDesk('rights', event), boxes: wc => this.boxes.watch(wc, () => 'embedded page', true), strip: () => this.rightsStrip(), changed: () => this.rightsChanged(),
      proxy: async to => { if (config.hostNames.length) await to.setProxy({ mode: 'pac_script', pacScript: this.proxy.address() }); await to.clearAuthCache(); await to.closeAllConnections(); },
    });
  }

  // An outside website, or the sign-in service with full rights: what stands below the Desk's bar in the Desk's place.
  get siteShown() { return !!this.outside && (this.outside.shown || this.rights.shown); }
  siteHas(wc) { return !!this.outside && (this.outside.has(wc) || this.rights.has(wc)); }
  rightsStrip() { if (this.rights.view) this.showPage('rights', 'rights', this.rights.state); else this.hidePage('rights'); }
  rightsChanged() {
    if (this.state.ending) return;
    if (this.rights.shown) { this.lower(); this.outside.hide(); this.closeFind(); }
    this.rightsStrip();
    this.deskGround();
    this.layout();
    this.focus();
    this.copies();
  }

  nameUs() { const c = core.clientCookie(this.config); return c && !this.state.ending ? this.session.cookies.set(c).catch(() => this.log('sign-in: the name of this program could not be left')) : Promise.resolve(); }

  // The bytes a cancelled download leaves for a moment: in our own folder, and never for long. A file that something holds is tried again each minute.
  emptyDrop() {
    win.emptyFolder(this.drop);
    const again = () => {
      const stay = win.emptyFolder(this.drop);
      if (stay && !this.dropStays) this.log(`download: ${stay} left behind and not deleted yet`);
      this.dropStays = stay;
      if (stay && !this.state.ending) this.dropping = setTimeout(again, MINUTE);
    };
    clearTimeout(this.dropping);
    this.dropping = setTimeout(again, 2000);
  }

  async useProxy(port, password) {
    this.proxy = new core.ProxyRule(this.config.hostNames, port || 0, password);
    this.state.open = !!port;
    if (this.config.hostNames.length) await this.session.setProxy({ mode: 'pac_script', pacScript: this.proxy.address() });
    await this.session.clearAuthCache();
    await this.session.closeAllConnections();
    if (this.rights) await this.rights.proxied();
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
      if (this.asks && !this.asks.isDestroyed() && e.sender === this.asks.webContents && e.senderFrame && !e.senderFrame.parent && e.senderFrame.origin === core.PAGES) return this.silentSaid(name, parsed(args));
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
    ipcMain.on('wc-passkey', (e, open) => { if (lives(this.desk) && e.sender === this.desk.webContents) { this.passkeys = Math.max(0, this.passkeys + (open ? 1 : -1)); if (!open && !this.passkeys) this.phone.passkeyEnded(); } });
    // The sign-in page's own question for a passkey: whether it waits for "Show QR", and that it came.
    const atPhone = e => { const f = deskFrame(e); return !!f && !f.parent && f.origin === this.config.sign_in_site; };
    ipcMain.on('wc-phone-holds', e => { e.returnValue = lives(this.desk) && e.sender === this.desk.webContents && this.phone.holds(); });      // it may come before the engine says which page this is
    ipcMain.on('wc-phone-asked', e => { if (atPhone(e)) this.phone.asked(); });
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
    ipcMain.on('wc-escape', (e, used, changed, ago) => {
      const f = deskFrame(e), top = !!f && !f.parent;
      // Nothing of the Desk's had a use for it, so nothing of it is open there.
      if (this.over && top && used === false && changed === false) this.lower();
      if (!f && !this.siteHas(e.sender)) return;
      // The Desk's own page says it itself for what it closes (escaped); it may write a value that is there already.
      if (this.escapes.said('page', used !== false || (changed !== false && !(top && this.deskRuns())), up() - (Number.isFinite(ago) ? Math.max(0, ago) : 0))) this.escapedTwice();
    });
    ipcMain.on('wc-in-call', e => { const f = deskFrame(e); if (f && f.origin === this.config.chat_site) this.callAt = up(); });
    ipcMain.on('wc-file-link', e => { if (this.outside && e.senderFrame && this.outside.has(e.sender)) this.outside.fileLink(e.senderFrame); });
    ipcMain.on('wc-share', (e, on) => { const f = deskFrame(e); if (f && f.origin === this.config.chat_site && this.block.runs(f.frameToken, on === true, up())) this.copies(); });
    ipcMain.on('wc-click', e => { if (deskFrame(e)) this.clicked(e.sender); });
    ipcMain.on('wc-key', (e, input) => { if (input && typeof input === 'object') this.engineKey(e.sender, e.senderFrame, core.keyOf(input)); });
    app.on('login', (e, wc, details, info, answer) => { e.preventDefault(); const a = this.passwordFor(info, wc); if (a) answer(a.user, a.password); else answer(); });
    // No way round a wrong certificate, and no certificate of the PC goes to a site.
    app.on('certificate-error', (e, wc, address, error, cert, answer) => { e.preventDefault(); this.log(`page: certificate refused, ${error}, ${core.kindOf(this.config, address)}`); answer(false); });
    app.on('select-client-certificate', (e, wc, address, list, answer) => { e.preventDefault(); answer(); });
    powerMonitor.on('suspend', () => this.log('window: the PC goes to sleep'));
    powerMonitor.on('resume', () => { this.log('window: the PC woke'); this.faults.woke(); });
    for (const what of ['display-added', 'display-removed']) screen.on(what, () => this.log('window: the screens changed'));
    powerMonitor.on('lock-screen', () => { this.log('window: locked'); if (this.locks) this.locks(true); this.pcLocked = true; this.lookAtCall(); if (this.phone.shows) this.refresh(); });
    powerMonitor.on('unlock-screen', () => { this.log('window: unlocked'); this.pcLocked = false; this.lookAtCall(); if (this.phone.shows) this.refresh(); });
  }

  tellPage(slot) { if (slot.ready && lives(slot.view)) slot.view.webContents.send('wc', 'state', slot.state); }
  onDesk() { const wc = lives(this.desk) && this.desk.webContents; return !!wc && core.originOf(wc.getURL()) === this.config.deskOrigin; }
  // false: the Desk is not there, and nothing was said.
  tellDesk(name, value, bytes) { if (!this.state.deskReady || !this.onDesk()) return false; this.desk.webContents.mainFrame.send('wc', name, JSON.stringify(value === undefined ? null : value), bytes); return true; }

  pageSaid(slot, name, args) {
    const call = core.parsePageCall(slot.page, name, args);
    if (!call) { this.log("bridge: a page's call was refused"); return; }
    if (call.what === 'act') { this.act(call.act, call.id, slot); return; }
    slot.ready = true;
    slot.view.webContents.send('wc', 'look', JSON.stringify(this.theme));      // it may have changed while the page loaded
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
        if ((this.wiping || (this.due && this.due.told)) && core.isDeskPage(this.config, this.desk.webContents.getURL())) { this.loadDesk(); break; }
        s.deskReady = true;
        this.callGone();
        this.tellDesk('helper', s.helper);
        if (s.ready) this.tellDesk('update', { version: s.ready });
        if (s.on) this.tellDesk('support', { type: 'state', state: 'allowed', helper: s.on.name });
        if (this.rights.view) this.tellDesk('rights', { type: 'open', case: this.rights.case });      // the Desk loaded again
        break;
      case 'takesKeys': s.takesKeys = true; break;      // this page answers a key that has an id
      case 'keyTaken': this.silent.taken(call.id); break;
      case 'notify': if (this.notices.tell(call.kind, call.count, this.away)) this.notice(call.kind); break;
      case 'call': this.calls.set(call.call, up()); this.lookAtCall(); break;
      case 'unsaved': s.unsaved = call.names; s.givenUp = []; if (s.asking) { this.stillAsks(); this.refresh(); } break;
      case 'keepOffline':
        // Not from a page whose person has left or is on the way out: an answer of the server may come after the sign-out.
        if (this.page !== this.undressed && !this.wiping && !this.out && !(this.due && this.due.told)) this.offline.keep(call.inbox, call.tasks, up());
        break;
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
      case 'putAway': this.putAway(); break;
      case 'escaped': if (this.escapes.said('desk', call.used)) this.escapedTwice(); break;
      case 'restartForUpdate': this.quit(true, true); break;      // also when the update is gone meanwhile: then the updater's no is said
      case 'web.sites': if (!this.outside.setSites(call.sites)) this.log('web: the list was refused'); break;
      case 'web.open': {
        const code = this.outside.open(call.id);
        if (!code) this.rights.show(false);
        if (!code) { this.webPage(); this.refresh(); this.focus(); }
        this.answerDesk(call.n, code);
        break;
      }
      case 'look': if (this.page !== this.undressed) this.dress(call); break;      // not from the page of somebody who signed out
      case 'web.answered': this.outside.answered(call.id, call.state); break;
      case 'web.mark': this.markSaid = true; this.nameMark = call.mark && { ...call.mark, at: up() }; this.markNow(); this.layout(); break;
      case 'web.over': { const code = call.on ? this.lift() : ''; if (!call.on) { this.lower(true); this.focus(); } this.answerDesk(call.n, code); break; }
      case 'web.tab': if (this.deskInFront() && this.outside.tab(call.id)) { this.rights.show(false); this.webPage(); this.focus(); } break;
      case 'web.show': this.rights.show(false); this.outside.show(); this.focus(); break;
      case 'web.hide': this.outside.hide(); this.focus(); break;
      case 'rights.open': this.answerDesk(call.n, this.deskRuns() && this.deskInFront() ? this.rights.open(call.id) : 'not_now'); break;
      case 'report': this.report(call.report).then(code => this.answerDesk(call.n, code), () => this.answerDesk(call.n, 'not_now')); break;
      case 'rights.time': this.rights.told(call.id, call.left); break;
      case 'rights.close': this.rights.close(call.id); break;
      case 'rights.show': this.rights.show(true); break;
      case 'rights.hide': this.rights.show(false); break;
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
  overDesk() { return !this.deskInFront() || this.siteShown || !!this.full || this.watch.covered || !!(this.slots.find && this.slots.find.page); }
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
    this.lower(true);
    this.switched('');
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
    this.silent.clear();
    this.undressed = this.page;
    this.dress(null);
    s.turn++;
    this.offline.clear();
    this.notices.clear();
    this.callGone();
    s.unsaved = s.givenUp = [];
    this.stillAsks();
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
    this.webOut().catch(() => {});      // the wipe below waits for it
    this.emptyDrop();
    this.nameUs();
    this.block.clear();
    this.block.setting(true);
    this.copiesAt = Infinity;
    this.copies();
    this.refresh();
  }

  webOut() { this.markSaid = false; this.markCover.clear(); this.nameMark = null; this.markNow(); return this.outside ? Promise.all([this.outside.wipe(), this.rights.wipe()]) : Promise.resolve(); }

  // What our sites keep in the engine (sign-ins, lists, drafts, what works without a connection) goes at a sign-out, as on a thin client: the next
  // person may sit at the same PC. Not at once: the Desk's sign-out still needs it, and so does each app's own. It goes when the Desk has been
  // left and the page after it is quiet, when nothing can be reached, or before the Desk comes again. The Desk asks about files and unsaved work before
  // it says that somebody signs out.
  leaves(told) {
    if (!this.due) {
      // While a wipe runs, a page that says so may have kept something since it began: one more.
      if (!this.holds && !(told && this.wiping)) return;
      this.due = { told: false, since: null, seen: false };
      if (!win.markOut(this.data)) this.log('sign-out: its mark could not be written');
    }
    // Somebody was in since the sign-out that waits: now that one leaves, and what came in between goes too.
    if (this.due.seen) Object.assign(this.due, { since: null, seen: false });
    if (told || this.mixed) this.due.told = true;
    if (!core.isDeskPage(this.config, this.desk.webContents.getURL())) { if (this.due.since === null) this.leftAt = up(); this.due.since ??= this.navAt; }
  }
  // The Desk's sign-out was asked for. While the server has not answered it, nothing is wiped (it needs the sign-in's cookies), and every try to load goes there
  // and never to the Desk. The mark on the disk is written here too: a page may go there without a word, and a new start wipes in any case.
  goesOut(address) {
    if (!core.isSignOut(this.config, address)) return;
    this.leaves(true);
    this.out = { at: address, reached: false, refusals: this.out ? this.out.refusals : 0 };
    this.offline.clear();
    clearTimeout(this.settling);
  }
  // The server ended its own sign-in and led on. When the sign-in service's sign-out does not come through, the next try is that one: the service still knows the person.
  ledOut(address) {
    if (!this.out || core.isSignOut(this.config, address)) return;
    this.out.reached = true;
    if (core.isServiceSignOut(this.config, address)) this.out.at = address;
  }
  // A page came. The Desk's own page is no answer to the sign-out, unless the server led there.
  wentOut(address, status) {
    if (!this.out || !(status >= 100 && status < 500) || status === 407 || (!this.out.reached && core.isDeskPage(this.config, address))) return;
    this.out = null;
    this.settle();
  }
  // The server answered the sign-out with an error of its own (500 and the like; not 502 to 504, where nobody answered). It may do so for ever, and nobody
  // could sign in on this PC: after some of them the wait ends, and what our sites kept goes before the Desk comes.
  refusedOut(status) {
    if (!this.out || !(status >= 500) || [502, 503, 504].includes(status) || ++this.out.refusals < REFUSALS) return;
    this.log('sign-out: the server answers with errors only, it is not asked any more');
    this.out = null;
    this.state.retries = 0;
  }
  settle() {
    clearTimeout(this.settling);
    if (!this.out && this.due && this.due.since !== null) this.settling = setTimeout(() => this.wipe(), SETTLED);
  }
  async person() {
    const of = async name => { const [c] = await this.session.cookies.get({ url: this.config.deskOrigin, name }).catch(() => []); return c ? c.value : ''; };
    return { sid: await of('sid'), user: await of('user_id') };
  }
  // ---- "Report error" (report.js; CONTRACT.md 24)
  // A page directly inside the Desk's own page did not open: the Desk says so, and has the button.
  frameFailed(wc, frame, address, status, error) {
    const failed = this.onDesk() && frame && frame.parent === wc.mainFrame ? core.frameFailure(address, status, error, frame.name) : null;
    if (failed) { this.log(`page inside the Desk: did not open (${status || error})`); this.tellDesk('frame', failed); }
  }

  // The person whose session the Desk runs in, with the names our log may not hold; null while nobody is in.
  async reporter() {
    const plain = v => { try { return decodeURIComponent(v); } catch { return ''; } };
    const user = plain((await this.person()).user), [full] = await this.session.cookies.get({ url: this.config.deskOrigin, name: 'full_name' }).catch(() => []);
    if (!user || user === 'Guest' || !this.deskRuns()) return null;
    const token = await this.desk.webContents.mainFrame.executeJavaScript("(() => { try { return String(JSON.parse(document.getElementById('ph-tc-data').textContent).csrf || ''); } catch { return ''; } })()").catch(() => '');
    // The token is the session's own: once somebody else is in, the ERP takes nothing with it, so no report goes under the next person's name.
    return { user, names: [full ? plain(full.value) : ''].filter(Boolean), token: typeof token === 'string' && /^[A-Za-z0-9]{16,128}$/.test(token) ? token : '' };
  }
  // In the person's session, with the token that the Desk's page was given; the page itself sends nothing.
  async postReport(call, body, { token }) {
    if (!token) return null;
    const r = await this.session.fetch(`${this.config.deskOrigin}/api/method/erpnext_drive_integrations.error_reports.api.${call}`, { method: 'POST', cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(60000),
      headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-Frappe-CSRF-Token': token }, body: JSON.stringify(body) });
    return (await r.json()).message;
  }
  async report(call) {
    if (!call) return 'bad_request';
    const person = this.deskInFront() ? await this.reporter() : null;
    if (!person) return 'not_now';
    let picture = null;
    try { picture = await Promise.race([this.reportPicture(call, this.reports.sentence(call, person)), new Promise(done => setTimeout(done, 1900, null))]); } catch { /* the report goes without one */ }
    const after = await this.reporter();
    if (!after || after.user !== person.user) return 'not_now';      // the picture could be the next person's
    if (!picture) this.log('report: without a picture');
    this.reports.take(call, person, picture, win.lastOf(this.logger.file, 256 * 1024));
    return '';
  }
  // Grey, of the size of the Desk's page area, with the fixed words and the sentence. No picture of the page is taken.
  async reportPicture(call, message) {
    const scale = screen.getDisplayMatching(this.window.getBounds()).scaleFactor, at = this.desk.getBounds(), width = Math.round(at.width * scale), height = Math.round(at.height * scale);
    if (!(width > 0 && height > 0 && width <= SIDE && height <= SIDE)) return null;
    const view = new WebContentsView({ webPreferences: { session: this.ownSession, sandbox: true, contextIsolation: true, nodeIntegration: false } });
    try {
      view.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
      await view.webContents.loadURL('about:blank');
      const address = await view.webContents.executeJavaScript(`(${drawGrey})(${width}, ${height}, ${JSON.stringify(words(call, message, this.reports.grey, width, height))})`), jpeg = Buffer.from(String(address).replace(/^data:image\/jpeg;base64,/, ''), 'base64');
      return jpeg.length && jpeg.length <= PICTURE ? jpeg : null;
    } finally { view.webContents.close(); }
  }

  // While no page with a person in it is there, an app's site is asked only by what is still going away with the last one: a frame has a process of
  // its own, and ends later than the Desk. The sign-in needs the Desk's site and its own.
  goesOn(address) {
    const o = core.originOf(address);
    let at = '';
    try { at = lives(this.desk) ? this.desk.webContents.mainFrame.url : ''; } catch { /* its process has just ended: no page is there */ }
    return lives(this.desk) && !core.keepsThings(this.config, at) && o !== this.config.deskOrigin && o !== this.config.sign_in_site;
  }
  veil(on) { if (this.veiled === on) return; this.veiled = on; this.layout(); if (!on) this.focus(); }
  // A page with a person in it is there. It can keep things from now on, long before it has finished loading, and a sign-out, a pause or the end of
  // Windows can come before that. Who it is, is settled when it has finished (arrived).
  committed(status, address) {
    const page = ++this.page, at = this.navAt;
    const ours = status === 200 && core.keepsThings(this.config, address);
    this.veil(ours && !!(this.past.size || this.leftover || this.unfinished));
    if (!ours) return;
    this.deskCame = true;
    if (this.due) this.due.seen = true;
    const first = !this.holds;
    if (first) { this.holds = true; this.first = page; this.who = {}; }
    this.person().then(who => {
      // It may have come with the sign-in of somebody who has left, or beside what a wipe could not remove.
      const past = this.past.has(who.sid) || this.pastAt >= at || this.leftover || this.unfinished, seen = () => { if (this.page === page) this.veil(false); };
      if (first && !past) { if (this.first === page) this.who = who; return seen(); }
      if (!this.holds || this.mixed || (!past && core.samePerson(this.who, who))) return seen();
      this.mixed = true;
      win.markOut(this.data);
      if (this.page !== page) { if (this.due) this.due.told = true; return; }
      // At once: with a slow frame in it the page could take long to finish, and the person would be at work.
      // `seen`: when that one signs out before the page goes, what they kept goes too.
      this.due ??= { told: true, since: past ? this.wipedTo : at, seen: true };
      this.due.told = true;
      if (past) this.pasts++;
      this.loadDesk();
    });
  }
  // Somebody is in the Desk. When no page said that the last one signed out, and the ERP names the same user, only a sign-in was renewed. Anybody
  // else gets the Desk again, after the wipe.
  async arrived() {
    const page = this.page, before = this.wiping, who = await this.person(), wiping = before || this.wiping;
    if (this.state.ending || this.page !== page) return;
    const other = this.mixed || (this.first !== page && !core.samePerson(this.who, who));
    if (!this.due && !wiping && this.holds && other) { win.markOut(this.data); this.due = { told: true, since: this.navAt, seen: true }; this.loadDesk(); return; }      // by redirects alone
    const due = this.due;
    if (wiping) { await wiping.catch(() => {}); if (!this.state.ending && this.page === page) this.loadDesk(); return; }
    if (due && due.told) return;
    if (due && other) { due.told = true; this.loadDesk(); return; }
    this.who = who;
    // The engine writes cookies every 30 seconds. When Windows ends, or the power goes, before that, the next start would not know this person.
    this.session.cookies.flushStore().catch(() => {});
    this.due = null;
    this.askCopies();
    this.first = this.pasts = 0;
    this.mixed = false;
    clearTimeout(this.settling);
    this.holds = true;
    if (!this.incomplete) win.markIn(this.data);
    this.log('sign-in: somebody is in');
    // What the version on CEF kept, its sign-in too. Only now: until this one works, that one is the way back.
    if (!this.oldGone) fs.rm(path.join(this.data, 'profile'), { recursive: true, force: true, maxRetries: 3 }, e => { if (e) this.log(`files: the old profile stays, ${e.code}`); });
    this.oldGone = true;
    // Only now: a page that gives way again must not be the one that heard the end of a report.
    void this.reports.back().catch(() => {}).then(() => this.reports.soon());
  }
  // `again`: the Desk comes next, so the page that still stands there goes first. Else a sign-in page is there, for some seconds already.
  wipe(again) { return this.wiping ??= this.wipeNow(again).finally(() => { this.wiping = null; }); }
  // No page of before may write after the wipe. One that does not give way is ended, and none is asked about unsaved work: the Desk did that.
  async emptied() {
    const view = this.desk, there = () => lives(view) && !['', 'about:blank'].includes(view.webContents.mainFrame.url), wait = ms => new Promise(d => setTimeout(d, ms));
    if (!there()) return;
    this.empties = true;
    view.webContents.loadURL('about:blank').catch(() => {});
    for (const end = up() + LEAVES; there() && up() < end;) await wait(50);
    if (there()) { this.log('sign-out: a page did not give way'); view.webContents.forcefullyCrashRenderer(); }
    await wait(UNLOADS);
    this.empties = false;
  }
  // The cookies of those who have left; gives those it found. Whether some are still there: `leftover`.
  async cookiesOut() {
    const s = this.session, old = async () => core.cookiesToGo((await s.cookies.get({})).map(c => ({ ...c, at: this.cookieAt.get(core.cookieKey(c)) || 0 })), this.wipedTo, this.past);
    const go = await old();
    for (const c of go) await s.cookies.remove(`https://${c.domain.replace(/^\./, '')}${c.path}`, c.name).catch(() => {});
    this.leftover = !!go.length && !!(await old()).length;
    return go;
  }
  async wipeNow(again) {
    const due = this.due, s = this.session;
    clearTimeout(this.settling);
    if (!due) return;
    this.due = null;      // a sign-out from here on is one of its own
    this.offline.clear();      // nobody's copy outlives what our sites kept
    this.holds = this.mixed = false;
    this.first = 0;
    if (this.who.sid && this.who.sid !== 'Guest') this.past.add(this.who.sid);
    this.who = {};
    this.incomplete = this.leftover = this.unfinished = true;      // until it is known
    this.wipedTo = due.since === null ? up() : due.since;
    if (again) { await this.emptied().catch(() => { this.empties = false; }); this.leftAt = up(); }
    const since = due.since === null ? up() : due.since, at = lives(this.desk) ? this.desk.webContents.getURL() : '';
    this.wipedTo = since;
    let late = null;
    const over = new Promise((_, no) => { late = setTimeout(() => no(new Error('late')), CLEARS); }), soon = p => Promise.race([p, over]);
    over.catch(() => {});
    const began = up(), slow = [], timed = (name, p) => soon(p).finally(() => { const ms = up() - began; if (ms > SLOW) slow.push(`${name} ${Math.round(ms / 1000)} s`); });      // for the log: what kept it
    const go = await timed('cookies', this.cookiesOut()).catch(() => []);
    const workers = await Promise.allSettled([timed('workers', s.clearStorageData({ storages: ['serviceworkers'] }))]);      // before what they could write to
    const done = await Promise.allSettled([...workers.map(w => w.status === 'fulfilled' ? 0 : Promise.reject(w.reason)), timed('storage', s.clearStorageData({ storages: ['filesystem', 'indexdb', 'localstorage', 'shadercache', 'websql', 'cachestorage'] })), timed('cache', s.clearCache()), timed('code', s.clearCodeCaches({})), timed('names', s.clearHostResolverCache()), timed('cookies on the disk', s.cookies.flushStore()), timed('outside websites', this.webOut())]);
    if (lives(this.desk)) this.desk.webContents.navigationHistory.clear();
    await soon(this.cookiesOut()).catch(() => { this.leftover = true; });      // one may have come meanwhile
    this.emptyDrop();
    clearTimeout(late);
    this.unfinished = done.some(d => d.status !== 'fulfilled');
    this.incomplete = this.leftover || this.unfinished;
    if (!this.unfinished) this.restarts = true;
    this.log('sign-out: what our sites kept is wiped' + (this.incomplete ? ', not all of it' : '') + (slow.length ? `; slow: ${slow.join(', ')}` : ''));
    // The sign-in page in front had begun with a cookie of before: it begins again, but never under somebody's hands.
    const here = lives(this.desk) ? this.desk.webContents.getURL() : '';
    if (!this.state.ending && !this.touched && !this.passkeys && at && here === at && core.atSignIn(this.config, at) && (this.unfinished || go.some(c => core.reaches(c, at)))) this.loadDesk();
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
        s.givenUp = s.unsaved;
        s.unsaved = [];
        if (forPause) { this.readUpdateFiles(); this.takeBack(); } else this.quit(false, s.thenUpdate);
        break;
      }
      case 'open_site': if (!this.outside.open(id)) { this.webPage(); this.focus(); } break;
      case 'show_site': this.outside.activate(id === '-' ? '' : id); this.webPage(); this.focus(); break;
      case 'close_site': this.outside.close(id); this.webPage(); this.focus(); break;
      case 'back': case 'forward': case 'reload': this.outside.turn(id, name); this.focus(); break;
      case 'drawn': if (this.nameMark && !this.markDrawn) { this.markDrawn = true; this.layout(); } break;
      case 'new_tab': this.outside.newTab(); this.focus(); break;
      case 'end_rights': this.rights.end(); break;
      case 'go': this.outside.go(id); break;
      case 'ask': this.outside.ask(id); break;
      case 'ask_cancel': this.outside.askCancel(); break;
      case 'pick': this.picked(id); break;
      case 'press': this.phone.press(); break;
      case 'qr': this.phone.qr(); break;
      case 'typed': this.phone.typed(id); break;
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
    this.silent.look();
    if (s.on) this.showPage('support', 'support-bar', { name: s.on.name, code: s.on.covered ? 'covered' : '' }); else this.hidePage('support');
    this.phone.look();
    if (s.signIn && !page && this.phone.shows) this.showPage('phone', 'phone', this.phone.state); else this.hidePage('phone');
    if (s.noteLeft) this.showPage('note', 'download', { code: s.note }); else this.hidePage('note');
    this.webPage();
    this.layout();
    if (this.outside) this.outside.look();
    this.copies();
  }
  // Our own page in a tab came or went: the keyboard goes along.
  webChanged() {
    this.deskGround();
    this.layout();
    this.webPage();
    const { page } = this.outside.state, n = page ? page.n : 0;
    if (n === this.webAt) return;
    this.webAt = n;
    if (this.outside.shown && !this.rights.shown && this.deskInFront()) this.focus();
  }
  webPage() { if (this.outside && (this.outside.shown || (this.slots.web && this.slots.web.page))) this.showPage('web', 'web', { ...this.outside.state, covered: this.webCovered }); }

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
      if (name !== 'mark') this.ground(name, view);
      const wc = view.webContents;
      this.boxes.watch(wc, () => 'local page');
      const only = e => { if (e.url !== 'about:blank' && !(e.isMainFrame && core.originOf(e.url) === core.PAGES)) e.preventDefault(); };
      wc.on('will-frame-navigate', only);
      wc.on('will-redirect', e => e.preventDefault());
      wc.setWindowOpenHandler(() => ({ action: 'deny' }));
      wc.on('before-input-event', (e, input) => this.onKey(wc, e, input, ['web', 'find', 'rights'].includes(name) ? 'web' : 'page'));
      wc.on('render-process-gone', () => { this.log('page: its process ended by itself'); slot.page = slot.state = ''; view.setVisible(false); if (name === 'mark') { this.markDrawn = false; this.layout(); } setTimeout(() => { if (name === 'mark') this.markNow(); else { this.refresh(); this.focus(); } }, 1000); });
      wc.on('content-bounds-updated', e => e.preventDefault());
    }
    if (slot.page !== page) {
      this.log('page: ' + page);
      Object.assign(slot, { page, state, ready: false });
      slot.view.webContents.loadURL(`${core.PAGES}/${page}.html`).catch(() => {});
      slot.view.setVisible(true);
      this.layout();
      if (name === 'page' || name === 'find') this.focus();
    } else if (slot.state !== state) {
      slot.state = state;
      if (name === 'phone') this.focus();      // the field came or went
      if (page === 'support-ask') this.questionShown(); else this.tellPage(slot);
    }
  }

  // ---- the Desk ----------------------------------------------------------------------------------------------------------

  loadDesk() {
    const s = this.state;
    if (s.ending || this.stopped) return;      // whoever asks, also after waiting for something
    s.deskTrying = true;
    if (this.wiping || (this.due && this.due.told && !this.out)) {
      if (this.waits) return;
      this.waits = true;
      const on = () => { this.waits = false; this.loadDesk(); };
      this.wipe(true).then(on, on);
      return;
    }
    s.deskFailed = s.signInFailed = false;
    s.retryAt = 0;
    const fresh = !this.desk;
    if (fresh) this.makeDesk();
    const wc = this.desk.webContents, may = () => !wc.isDestroyed() && !s.ending && !this.stopped;
    // Never as somebody who has left: their sign-in may have come back, or could not be removed.
    const clean = async () => {
      if (!this.past.size && !this.leftover) return true;
      let late = null;
      const over = new Promise(d => { late = setTimeout(d, CLEARS, false); });
      const ok = await Promise.race([this.cookiesOut().then(() => !this.leftover, () => false), over]);
      clearTimeout(late);
      return ok;
    };
    const go = async () => {
      if (this.out) { if (may()) wc.loadURL(this.out.at).catch(() => {}); return; }
      // Something of the last person is still there, and the engine may clear it later, with the next one's things: a new start deletes it before the
      // engine opens it. Without the mark on the disk it would not, and one that could not is not followed by another: then the Desk stays closed, and
      // each try begins with a wipe.
      if (this.unfinished) {
        if (!may()) return;
        if (this.restarts && win.markOut(this.data)) { this.restart(); return; }
        this.due ??= { told: true, since: this.wipedTo, seen: false };
        this.log('sign-out: what is left could not be cleared');
        this.loadFailed(0, '');
        return;
      }
      // A second page in a row with one: not again and again, but as when the Desk cannot be reached, with longer and longer pauses.
      const ok = await clean() && this.pasts < 2;
      if (!may()) return;
      if (this.pasts > 1) this.pasts = 1;
      if (ok) wc.loadURL(this.config.desk).catch(() => {}); else { this.log('sign-out: a sign-in could not be removed'); this.loadFailed(0, ''); }
    };
    if (fresh) wc.files.start(true).catch(() => this.log('download: files cannot be watched')).then(go); else go();
    this.layout();
  }

  // The box about a Desk that does not answer: a small window of ours in front of our own, which takes nothing meanwhile. Windows' own box would take every key
  // at once, also the Enter meant for the Desk. -> whether to load again; no window in front, or none that can be made, is a no.
  askSilent(signal) {
    return new Promise(done => {
      const at = this.window.getBounds(), width = 420, height = 190;
      const b = this.asks = new BrowserWindow({ parent: this.window, modal: true, show: false, x: Math.round(at.x + (at.width - width) / 2), y: Math.round(at.y + (at.height - height) / 2), width, height, title: this.config.name, backgroundColor: this.shades.canvas,
        resizable: false, minimizable: false, maximizable: false, fullscreenable: false, skipTaskbar: true, webPreferences: { session: this.ownSession, sandbox: true, contextIsolation: true, nodeIntegration: false, spellcheck: false } });
      let since = Infinity, kept = -Infinity;
      const end = again => {
        signal.removeEventListener('abort', gone);
        if (this.asks !== b) return;
        const front = !b.isDestroyed() && b.isFocused();
        this.asks = this.silentSays = null;
        if (!b.isDestroyed()) b.destroy();
        if (front && !this.state.ending && !this.window.isDestroyed()) this.window.focus();
        done(again);
      };
      const gone = () => end(false), wc = b.webContents;
      this.silentSays = act => { const again = Silent.chose(act, up() - since); if (again !== null) end(again); };
      signal.addEventListener('abort', gone);
      wc.on('before-input-event', (e, input) => { if (!Silent.takes(input, up() - since)) { e.preventDefault(); if (input.key === 'F4') kept = up(); } });
      b.on('page-title-updated', e => e.preventDefault());
      b.on('close', e => { e.preventDefault(); if (up() - kept > 500) end(false); });      // its X is "Wait"; Alt+F4 does nothing, as in our window
      wc.on('will-navigate', e => e.preventDefault());
      wc.setWindowOpenHandler(() => ({ action: 'deny' }));
      wc.on('render-process-gone', gone);
      wc.loadURL(`${core.PAGES}/silent.html`).then(() => {
        if (this.asks !== b) return;
        if (!this.window.isFocused()) { end(false); return; }      // the person went elsewhere meanwhile
        b.show();
        since = up();
      }).catch(gone);
    });
  }
  silentSaid(name, args) {
    const call = core.parsePageCall('silent', name, args);
    if (!call) { this.log("bridge: a page's call was refused"); return; }
    if (call.what === 'act') { this.silentSays(call.act); return; }
    this.asks.webContents.send('wc', 'look', JSON.stringify(this.theme));
    this.asks.webContents.send('wc', 'state', '{}');
  }

  // The person chose it in the box about a Desk that does not answer. Such a page does not give way, so its process is ended: nobody can ask it about unsaved work, and the box has said so.
  // Only the Desk: the program, the outside websites and an update go on.
  loadAgain() {
    const s = this.state, wc = lives(this.desk) ? this.desk.webContents : null;
    if (s.ending || this.stopped || this.again) return;
    this.log('page: the person loads the Desk again');
    const on = () => { clearTimeout(late); if (!this.again) return; this.again = false; s.deskLoaded = s.deskReady = false; this.loadDesk(); this.refresh(); };
    const late = setTimeout(on, LEAVES);      // should the engine not tell of the end
    this.again = true;
    if (!wc || wc.isCrashed()) { on(); return; }
    wc.once('render-process-gone', () => setImmediate(on));
    wc.forcefullyCrashRenderer();
  }

  restart() {
    if (this.state.ending) return;
    this.log('sign-out: a new start clears what is left');
    app.relaunch({ args: this.away ? ['--autostart'] : [] });
    this.end(true);
  }

  makeDesk() {
    const { config, state: s } = this, given = Buffer.from(JSON.stringify({ desk: config.deskOrigin, chat: config.chat_site, version: 'v' + this.version, rights: this.rights.able, signin: this.phone.able ? config.sign_in_site : '' })).toString('base64');
    const view = this.desk = new WebContentsView({ webPreferences: { session: this.session, sandbox: true, contextIsolation: true, nodeIntegration: false, nodeIntegrationInSubFrames: true, webSecurity: true, focusOnNavigation: false, plugins: true,
      backgroundThrottling: false, spellcheck: false, additionalArguments: ['--wc=' + given], disableBlinkFeatures: 'DocumentPictureInPictureAPI' } });
    const wc = view.webContents;
    this.deskGround();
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
    this.boxes.watch(wc, frame => this.boxFrom(frame));
    wc.on('before-input-event', (e, input) => this.onKey(wc, e, input, 'desk'));
    wc.on('will-frame-navigate', e => this.goes(wc, e, false));
    wc.on('will-redirect', e => this.goes(wc, e, true));
    wc.setWindowOpenHandler(d => { const click = this.takeClick(wc), from = wc.focusedFrame; setImmediate(() => this.newWindow(wc, from, d.url, click)); return { action: 'deny' }; });
    wc.on('will-attach-webview', e => e.preventDefault());
    wc.on('did-start-navigation', d => { if (d.isMainFrame && !d.isSameDocument) { this.navAt = up(); clearTimeout(this.settling); this.failed = false; this.goesOut(d.url); this.lower(); this.watch.goes(); this.coverAgain(); } });
    wc.on('did-redirect-navigation', d => { if (d.isMainFrame) this.ledOut(d.url); });
    const stays = () => { this.watch.stays(); this.coverAgain(); };
    wc.on('did-stop-loading', () => { this.settle(); if (!wc.isLoadingMainFrame()) stays(); });
    wc.on('input-event', (e, input) => { if (/^(?:rawKeyDown|keyDown|mouseDown|touchStart|pointerDown)$/.test(input.type)) this.touched = true; if (/^(?:mouseDown|mouseWheel|touchStart|pointerDown)$/.test(input.type)) this.escapes.clear(); });
    wc.on('did-navigate', (e, address, status) => { this.touched = false; this.passkeys = 0; this.phone.moved(); this.yesAt = -Infinity; view.ground = null; s.deskReady = false; this.started(); if (!core.isDeskPage(config, address)) this.dress(null); this.deskGround(); this.moved(address); this.wentOut(address, status); this.committed(status, address); this.pageGone(); this.watch.stays(); this.status = status; });
    wc.on('did-frame-navigate', (e, address, code, text, main, process, frame) => {
      if (!main) { this.yesAt = -Infinity; this.frameFailed(wc, webFrameMain.fromId(process, frame), address, code, 0); }
      const f = !main && address === 'about:blank' && this.emptying.size ? webFrameMain.fromId(process, frame) : null;
      if (f) this.emptying.delete(f.frameTreeNodeId);
    });
    wc.on('did-navigate-in-page', (e, address, main) => { if (main) this.moved(address); });
    // The engine's page of an error finishes too, with the address that failed: that is no page of ours, and the tries go on.
    wc.on('did-finish-load', () => { if (!this.failed) this.loaded(this.status, wc.getURL()); });
    wc.on('did-fail-load', (e, code, text, address, main, process, frame) => { if (!main) this.frameFailed(wc, webFrameMain.fromId(process, frame), address, 0, code); else { if (code === -3) { stays(); this.stayed(); } else { this.failed = true; this.callGone(); this.pageGone(); this.watch.stays(); if (code === EMPTY) { this.wentOut(address, this.answered); this.refusedOut(this.answered); } this.loadFailed(code, address); } } });
    wc.on('page-title-updated', (e, title) => this.window.setTitle(title));
    wc.on('will-prevent-unload', e => { if (this.leaving || this.empties || this.mayLeave()) e.preventDefault(); });
    wc.on('render-process-gone', () => { view.ground = null; this.callGone(); this.pageGone(); if (this.empties || this.again) return; this.silent.clear(); this.log('page: its process ended by itself'); this.loadFailed(0, ''); });
    wc.on('unresponsive', () => { this.lower(); this.watch.slow(); this.coverAgain(); this.log('page: slow to answer'); });
    wc.on('context-menu', (e, p) => this.menu(wc, p));
    wc.on('zoom-changed', (e, way) => this.zoom(wc, way === 'in' ? 1 : -1));
    wc.on('found-in-page', (e, r) => { if (s.finding && s.finding.wc === wc) this.showPage('find', 'find', { code: r.matches ? `${r.activeMatchOrdinal}/${r.matches}` : '0/0' }); });
    wc.on('enter-html-full-screen', () => { this.full = view; this.layout(); });
    wc.on('leave-html-full-screen', () => { this.full = null; this.fit(); this.layout(); });
    wc.on('content-bounds-updated', e => e.preventDefault());
    wc.on('destroyed', () => { if (this.desk !== view || s.ending) return; this.desk = null; this.callGone(); this.pageGone(); Object.assign(s, { deskLoaded: false, deskTrying: false, deskReady: false, retryAt: up() + 1000 }); this.refresh(); });
  }

  // The engine asks once for the Desk's page and once more for the apps' frames in it; the person answers once for one way out. The answer ends when a page or a frame has gone.
  mayLeave() {
    if (up() - this.yesAt < 3000) return true;
    const yes = this.askLeave();
    this.yesAt = yes ? up() : -Infinity;
    return yes;
  }
  // The question the engine would ask when a page wants to stay; its answer is needed at once, so it is Windows' own box.
  askLeave() {
    // A second box would have no owner and could lie behind our window. Nothing is lost: the page stays.
    if (this.boxes.open) { this.log('box: a page wanted to leave behind an open box, it stays'); this.boxes.front(); return false; }
    // While this box is open we hear no yes, and the updater would end us 10 seconds after it.
    const update = this.stopUpdater();
    const names = this.state.unsaved.join(', ') || this.config.name;
    const leaves = this.faults.holds(() => dialog.showMessageBoxSync(this.window, { type: 'none', title: this.config.name, message: `You have unsaved work in ${names}. If you close now, it will be lost.`, buttons: ['Keep working', 'Close anyway'], defaultId: 0, cancelId: 0, noLink: true })) === 1;
    if (update && leaves) setImmediate(() => this.quit(false, true));
    return leaves;
  }

  started() { this.silent.clear(); this.state.takesKeys = false; this.callGone(); this.block.clear(); this.copies(); this.state.unsaved = this.state.givenUp = []; if (this.stillAsks()) this.refresh(); this.state.chatsGo = false; this.chats.clear(); this.requests.newPage(); if (this.outside) { this.outside.hide(); this.rights.show(false); } this.closeFind(); }
  moved(address) {
    const s = this.state, a = core.parseAddress(address);
    const left = !!a && (a.origin !== this.config.deskOrigin || a.path === '/login' || a.path.startsWith('/login/')), signIn = core.atSignIn(this.config, address);
    const changed = left !== s.leftDesk || signIn !== s.signIn, leaves = left && !s.leftDesk;
    if (signIn !== s.signIn) { s.bluetooth = 'unknown'; s.bluetoothAt = 0; }
    s.leftDesk = left;
    s.signIn = signIn;
    // A session that ended elsewhere leaves the Desk without a word, or with one that comes too late.
    if (leaves && (s.deskEver || this.deskCame)) this.signedOut(false); else if (changed) this.refresh();
    if (a && !core.isDeskPage(this.config, address)) this.leaves(false);
  }
  loaded(status, address) {
    const s = this.state;
    if (!core.parseAddress(address)) return;      // about:blank while we are stopped
    // The way in to the server is down: as good as no connection.
    if ([407, 502, 503, 504].includes(status) || (this.out && status >= 500)) { this.refusedOut(status); return this.loadFailed(-status, ''); }
    if (!(status >= 100)) return;
    if (status === 200 && core.isDeskPage(this.config, address)) this.arrived();
    Object.assign(s, { deskTrying: false, deskLoaded: true, deskEver: true, deskFailed: false, retries: 0 });
    this.proxy.accepted();
    s.signInFailed = core.signInFailed(this.config, address, status);
    if (s.signInFailed) { this.log('page: the sign-in failed, ' + status); this.faults.happened('sign_in_failed', 'sign_in'); }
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
    if (e.isMainFrame) this.yesAt = -Infinity;      // the answer was for this one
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

  // An address of ours, typed in the box of the outside websites: as a link to it. false: the Desk has no place for it.
  ownLink(address) {
    // The Desk's host alone, as people type it, is the Desk too, whatever the path of its page.
    const link = address === this.config.deskOrigin + '/' ? { site: '', path: '' } : core.linkOf(this.config, address);
    if (!link || !this.deskRuns()) return false;
    if (link.path) this.newWindow(this.desk.webContents, null, address, true);
    else { this.log('site: a link for the Desk, desk'); this.tellDesk('open-link', { path: '/' }); }      // the Desk's page itself: it comes to the front
    return true;
  }

  newWindow(wc, frame, address, click) {
    const { config } = this;
    if (!address || address.startsWith('about:')) { this.log("window: a page's own window was refused"); return; }
    if (this.leaving) return;
    const go = core.decide(config, { address, click });
    if (go === 'web') return this.outsideLink(address);
    if (go !== 'load') { this.log('site: blocked in a new window, ' + core.kindOf(config, address)); return; }
    // Not a link, and not asked for as a file either: with the person's sign-in it would do what it says.
    if (core.originOf(address) === config.deskOrigin && core.hasCommand(address)) { this.log('site: blocked in a new window, an address with a command'); return; }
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
    if (input.type === 'keyUp') {
      if (this.taken.delete(input.code) || (this.over && from === 'web')) e.preventDefault();
      return;
    }
    if (input.type !== 'keyDown') return;
    this.escape(wc, input);
    if ((input.key === 'Control' ? !input.isAutoRepeat : !k.ctrl && !core.KeyHold.passes(input.key)) && this.switched('ctrl-up')) this.regain(200);      // it was let go where nobody heard it
    const word = this.switching.word(input.key);
    if (word && !k.alt) {
      e.preventDefault();
      this.taken.add(input.code);
      if (word !== 'enter' || !input.isAutoRepeat) this.say(word);
      return;
    }
    // Enter or an arrow still held down is none for a page, whoever has the keyboard by then: until it is let go.
    if (input.isAutoRepeat && this.taken.has(input.code) && Object.hasOwn(core.Switching.WORDS, input.key)) { e.preventDefault(); return; }
    const holds = from === 'desk' && this.hold.holds(now), what = core.route(k);
    // While the Desk lies above a website, no key is the website's.
    if (this.over && from === 'web' && what !== 'desk') { e.preventDefault(); this.taken.add(input.code); this.focus(); return; }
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
    // From an outside website the Desk takes the keyboard first; what is in front, the Desk decides.
    this.switching.begins(word);
    const web = from !== 'desk' || this.siteShown, id = word.startsWith('app-') && this.state.takesKeys ? this.silent.pressed(word) : '', tell = () => {
      const number = this.hold.start(word, up());
      if (number) this.tellDesk('hold', { n: String(number), box: this.hold.box, key: word, ...(id ? { id } : {}) }); else this.tellDesk('key', id ? { key: word, id } : word);
    };
    if (web) { this.desk.webContents.focus(); this.regain(core.KeyHold.LONGEST); }
    this.inTurn(tell, web);
  }
  // The popup's time is over: word is what the Desk hears. Ctrl+Esc opens Windows' Start menu, and Windows gives that key to nobody: our window loses the keyboard then.
  switched(word) {
    if (!this.switching.ends()) return false;
    if (word) this.say(word);
    return true;
  }
  // Words go to the Desk in the order of the keys, also when the first of them waits for the keyboard to be there.
  inTurn(go, wait) {
    if (!wait && !this.later.length) { go(); return; }
    if (this.later.push(go) === 1) setTimeout(() => { for (const f of this.later.splice(0)) f(); }, 30);
  }
  say(word) { this.inTurn(() => this.tellDesk('key', word)); }
  // The Desk had the keyboard for a word of its own and did nothing with the website in front: that one has it again.
  regain(ms) { clearTimeout(this.regains); this.regains = setTimeout(() => { if (!this.state.ending && !this.switching.on && !this.over && this.deskInFront() && this.siteShown) this.focus(); }, ms); }

  // ---- Esc twice puts the window away --------------------------------------------------------------------------------------

  // The page in front that the key goes to; null when Esc means something there or more than one thing could be meant.
  escapeWaits(wc) {
    const s = this.state, slot = Object.entries(this.slots).find(([, x]) => lives(x.view) && x.view.webContents === wc);
    if (this.over || s.finding || s.picking || s.asking || s.on || this.question.open || this.full || this.passkeys || up() - this.callAt < IN_CALL || (this.outside && this.outside.captures) || this.switching.on || this.hold.holds(up())) return null;
    if (slot) return (slot[0] === 'page' && core.COVERS.includes(slot[1].page)) || slot[0] === 'rights' || (slot[0] === 'web' && !(this.outside.state.page || {}).url) ? [] : null;
    if (this.siteHas(wc)) return ['page'];
    const f = this.desk && wc === this.desk.webContents ? wc.focusedFrame : null;
    return !f ? null : f.parent || !this.deskRuns() ? ['page'] : ['page', 'desk'];
  }
  escape(wc, input) {
    if (core.KeyHold.passes(input.key)) return;
    const waits = input.key === 'Escape' && !input.isAutoRepeat && !input.isComposing && !input.control && !input.alt && !input.shift && !input.meta ? this.escapeWaits(wc) : null;
    if (!waits) this.escapes.clear(input.key === 'Escape' ? up() : undefined); else if (this.escapes.press(up(), waits)) this.escapedTwice();
  }
  escapedTwice() {
    const { front } = this;
    if (!front || !this.window.isFocused() || !this.escapeWaits(front.webContents)) return;
    this.log('window: Esc twice');
    this.putAway();
  }
  askHeld(text) { this.tellDesk('hold', { n: String(this.hold.number), box: this.hold.box, text }); }

  engineKey(wc, frame, k) {
    const ours = this.desk && wc === this.desk.webContents, web = this.siteHas(wc);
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

  // Whether other programs may copy our window from the screen now.
  copies() {
    if (!this.window || this.window.isDestroyed()) return;
    const why = this.block.open(screen.getDisplayMatching(this.window.getBounds()).id, up(), !!this.state.on), blocked = !why;
    if (blocked === this.blocked) return;
    this.blocked = blocked;
    this.window.setContentProtection(blocked);
    if (this.markWindow && !this.markWindow.isDestroyed()) this.markWindow.setContentProtection(blocked);
    this.log('screen: copies of it are ' + (blocked ? 'blocked' : 'allowed, by the ' + why));
  }
  // The ERP has the setting. It is asked here and not by the Desk's page, so that no script in a page can say it. CopyBlock.said: what no answer means.
  async askCopies() {
    const { turn } = this.state;
    this.copiesAt = up() + COPIES_AGAIN * MINUTE;
    let said;
    try {
      const r = await this.session.fetch(this.config.deskOrigin + COPIES, { cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(10000) });
      if (r.status === 200) said = ((await r.json()).message || {}).screen_copies_blocked;
    } catch { /* no answer at all */ }
    if (turn !== this.state.turn || this.state.ending) return;
    if (!this.block.said(said)) this.copiesAt = up() + MINUTE;      // soon again
    this.copies();
  }

  // What to share is the person's pick, each time. Our own window is not among them.
  async pickScreen(answer, frame) {
    this.cancelPick();
    const own = [this.window, this.markWindow].filter(w => w && !w.isDestroyed()).map(w => w.getMediaSourceId().split(':')[1]), pick = this.state.picking = { answer, frame, items: [], sources: [] };
    let sources = [];
    try { sources = await desktopCapturer.getSources({ types: ['screen', 'window'], thumbnailSize: { width: 320, height: 180 } }); } catch { /* nothing to pick */ }
    if (this.state.picking !== pick) return;
    const isScreen = x => x.id.startsWith('screen:');      // the engine gives them in any order: screens first
    pick.sources = sources.sort((a, b) => isScreen(b) - isScreen(a)).filter(x => !own.includes(x.id.split(':')[1]) || isScreen(x)).slice(0, 60);
    if (!pick.sources.length) return this.cancelPick();
    pick.items = pick.sources.map((x, i) => ({ id: String(i), title: x.name, picture: x.thumbnail.isEmpty() ? '' : x.thumbnail.toDataURL() }));
    this.refresh();
  }
  picked(id) { const p = this.state.picking, source = p && p.sources[Number(id)]; if (!source) return; this.state.picking = null; if (p.frame) this.block.picked(p.frame, source, up()); p.answer({ video: source }); this.refresh(); }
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
        this.phone.lost();
        if (this.question.open || s.on) this.tellDesk('support', { type: 'ended', reason: 'lost' });
        this.question.clear();
        s.on = null;
        this.faults.happened('helper_crashed', 'node');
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
    if (line.t.startsWith('phone_')) { this.phone.said(line); return; }
    if (line.t === 'state') {
      this.log(`node: ${line.state}${line.state !== 'needs_approval' && /^[a-z_]{1,40}$/.test(line.code) ? ' ' + line.code : ''}`);
      s.needsApproval = line.state === 'needs_approval';
      s.code = s.needsApproval ? line.code : '';
      if (s.connected && line.state !== 'connected') this.faults.dropped();
      s.connected = line.state === 'connected';
      if (s.connected) { this.faults.soon(); this.reports.soon(); }
      if (s.connected) s.lostAt = s.retryAt = 0; else if (!s.lostAt) s.lostAt = up();
      if (s.connected) this.phone.look();      // before the page opens: whether this way is on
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
    this.lookAtCall();
    if (s.noteLeft && !this.away && !--s.noteLeft) this.refresh();      // it waits for a person who is away
    if (!this.configured) return;
    this.copies();
    if (this.nameMark) this.markNow();
    this.rights.tick();
    if (this.webCovered || (this.nameMark && this.siteShown && !lives(this.markWindow && !this.markWindow.isDestroyed() && this.slots.mark && this.slots.mark.view))) this.layout();
    if (now >= this.copiesAt && this.holds && !this.due) this.askCopies();
    this.offline.check(now, this.config.offline_hours);
    this.hangs.tick(now);
    this.watchDesk();
    this.watchOver(now);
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
    this.faults.updater(this.file_('update-status.json'));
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
    // Nobody asked for a restart, and the person can work again.
    if (!paused && this.updaterRun && this.updaterRun.alone && this.stopUpdater()) this.forgetAway();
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
    this.apply(true);
  }
  // We end only when the updater has said yes. With a no (nothing ready, a damaged file, one that is held) or without an answer we stay open.
  // alone: nobody asked for it, so nobody is told either. README.md of ../update has every case in a table.
  apply(alone) {
    if (this.updaterRun) { this.updaterRun.alone = this.updaterRun.alone && alone; return; }      // the same question is on its way
    const it = this.updaterRun = { alone, yes: false, stop: () => {} };
    const stop = win.askToSwitch(this.updater, alone ? ['apply', '--quiet'] : ['apply'], UPDATE_ANSWER, () => this.mayEnd(it), code => {
      this.updaterRun = null;
      if (this.state.ending) return;
      this.takeBack();
      if (it.alone) { this.log('update: did not work'); this.faults.update(this.state.ready); this.forgetAway(); } else this.updateFailed(code);
    });
    it.stop = stop;
  }
  // The question on Quit is there for unsaved work only: with none left it goes and the Desk is in front again. A pause has its own way (tick).
  stillAsks() {
    const s = this.state;
    if (!s.asking || s.forPause || s.unsaved.length) return false;
    s.asking = false;
    return true;
  }
  // "Close anyway", and we stay open all the same: the work is still there and not saved. The Desk says its list only when it changes.
  takeBack() {
    const s = this.state;
    if (s.givenUp.length) s.unsaved = s.givenUp;
    s.givenUp = [];
  }
  // The updater said yes, up to a minute after the press. The Desk could be used in that time: what is not saved now is asked about again.
  mayEnd(it) {
    const s = this.state;
    if (s.unsaved.length) {
      this.log('update: there is unsaved work again');
      this.stopUpdater();
      if (!s.asking || s.forPause) this.quit(true, true);
      return;
    }
    it.yes = true;
    this.end();
  }
  // Ends the updater before it changes anything. The update still waits.
  stopUpdater() {
    const it = this.updaterRun;
    if (!it || it.yes) return false;
    this.updaterRun = null;
    it.stop();
    this.takeBack();
    this.log('update: stopped');
    if (this.state.updateState === 'working') this.state.updateState = '';
    return true;
  }
  // Somebody asked for the update. The page "too-old" says the cause itself; in front of the Desk it is a box.
  updateFailed(code) {
    const s = this.state, word = core.updateWord(code);
    this.log('update: did not work');
    this.faults.update(s.ready);
    s.updateState = s.tooOld ? word : '';
    this.refresh();
    if (s.tooOld || this.telling) return;
    this.telling = true;
    this.bring();
    dialog.showMessageBox(this.window, { type: 'error', title: this.config.name, message: core.UPDATE_TEXTS[word], buttons: ['OK'], noLink: true }).catch(() => {}).then(() => { this.telling = false; });
  }
  // The next start is a person's own, or the window came to the front.
  forgetAway() { const t = core.pauseTry.read(win.readWhole(this.pauseFile, 4096) || ''); if (t && t.until) win.writeWhole(this.pauseFile, core.pauseTry.write({ good: t.good, until: '' })); }

  // Nothing of the sites runs on: not even the Desk under our page.
  stop() {
    const s = this.state;
    Object.assign(s, { asking: false, forPause: false, pauseWaits: false, unsaved: [], givenUp: [], deskLoaded: false, deskTrying: false, deskReady: false });
    this.callGone();
    this.cancelPick();
    this.closeFind();
    this.webOut().catch(() => {});      // the next wipe tries again
    if (lives(this.desk)) this.desk.webContents.loadURL('about:blank').catch(() => {});
  }

  // Gets the update if need be, then lets the updater switch: it waits for this program to end and starts the new one.
  update(ready) {
    const s = this.state;
    if (s.updateState === 'working' && !ready) return;
    s.updateState = 'working';
    this.refresh();
    if (ready) return this.apply(false);
    win.runQuietly(this.updater, ['check'], code => { this.readUpdateFiles(); if (s.ending) return; if (s.ready) this.update(true); else this.updateFailed(code); });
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
    this.stopUpdater();      // the person closes the program while the updater still looks: the next start installs the update
    // Full rights end at the server first. The Desk has a moment for it; else the ERP ends them when it hears nothing more from here.
    if (!now && this.rights && this.rights.view && !this.saidBye) { this.saidBye = true; this.rights.end(BYE, () => this.end()); return; }
    this.pageGone();
    this.silent.clear();
    s.ending = true;
    this.log('window: ends');
    this.faults.ends();
    this.reports.ends();
    clearInterval(this.timer);
    const late = setTimeout(() => { this.log('window: the engine took too long to end'); app.exit(0); }, 8000);
    this.offline.clear();
    this.trayShown(false);
    if (this.markWindow && !this.markWindow.isDestroyed()) this.markWindow.hide();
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
