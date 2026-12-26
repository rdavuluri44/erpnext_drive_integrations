// The outside websites: a part of the window below the Desk's bar, with a row of tabs of our own (CONTRACT.md 16). A session of its
// own in memory, wiped at the sign-out; its only way out is the filter (web.js). It tells the Desk what happened and decides no text.
'use strict';
const path = require('node:path');
const { WebContentsView, dialog, session, ipcMain } = require('electron');
const { fileName, originOf, parseAddress } = require('./core.js');
const { Sites, Filter, readNever, isFileAnswer, carried, Questions, LOCKS, SANDBOX } = require('./web.js');
const { Files, again } = require('./files.js');
const { readWhole } = require('./win.js');

const HAND_MOST = 60000;      // milliseconds a page has to take a file
const GIVEN_FOR = 10 * 60000;      // milliseconds a file picked from Drive waits for the website's question, and the other way round

// app: {config, tell(event, bytes), log, layout(), front(view), onKey(wc, e, input), hasClick(wc)}
class Outside {
  #tabs = []; #active = ''; #given = null; #wants = null; #file = Promise.resolve();
  shown = false;
  #talk = null;
  constructor(app, { never, dropFolder }) {
    this.app = app;
    this.dropFolder = dropFolder;
    this.sites = new Sites(readNever(readWhole(never, 1 << 20) || ''), [...app.config.hostNames, app.config.deskHost, ...app.config.sites.map(s => parseAddress(s).host)]);
    if (!this.sites.never) app.log('web: the list of what is never allowed is missing or damaged, so nothing opens');
    this.filter = new Filter(this.sites, { ...app.filter, blocked: () => app.log('web: an address was refused') });
  }

  async start() {
    const s = this.session = session.fromPartition('wc-web', { cache: false });      // no "persist:": memory only
    await this.filter.start();
    await s.setProxy(this.filter.rules);
    s.setSpellCheckerEnabled(false);
    s.setDownloadPath(this.dropFolder);
    for (const f of ['preload-common.js', 'preload-web.js']) s.registerPreloadScript({ type: 'frame', filePath: path.join(__dirname, f) });

    s.webRequest.onBeforeRequest((d, answer) => {
      if (/^(?:devtools|data|blob|about|chrome-extension):/i.test(d.url)) return answer({});
      const page = d.resourceType === 'mainFrame' || d.resourceType === 'subFrame';
      if (!this.sites.of(d.url.replace(/^ws/i, 'http'))) { if (page) this.#blocked(d.url, d.resourceType === 'mainFrame'); return answer({ cancel: true }); }
      // A page waits until the questions for files in its window are watched.
      const go = () => { if (page && d.webContents && d.webContents.files) d.webContents.files.sent.then(() => answer({})); else answer({}); };
      if (!d.uploadData) return go();
      const from = this.#siteOfFrame(d);
      if (from && from.upload) return go();
      const what = carried(d.uploadData);
      if (!what) return go();
      if (what === 'file') this.#uploadOff(from); else this.app.log('web: bytes of a page were not sent');
      answer({ cancel: true });
    });
    // A site's own worker could answer in the server's place, and then nothing below is said to the engine.
    s.webRequest.onBeforeSendHeaders((d, answer) => answer({ cancel: Object.keys(d.requestHeaders).some(k => k.toLowerCase() === 'service-worker') }));
    // Without the tick a file is stopped before the engine takes it for a download, and the page has every right but that one.
    s.webRequest.onHeadersReceived((d, answer) => {
      if (d.resourceType !== 'mainFrame' && d.resourceType !== 'subFrame') return answer({});
      const site = this.sites.of(d.url), headers = { ...d.responseHeaders };
      // A window that a page opened has that page's limits; the engine would refuse it a page that wants no opener.
      if (d.resourceType === 'mainFrame' && d.webContents && d.webContents.opened) for (const k of Object.keys(headers)) if (/^cross-origin-opener-policy/i.test(k)) delete headers[k];
      const may = site && site.download;
      if (!may && isFileAnswer(headers, true) && d.statusCode < 300) { this.#downloadOff(site); return answer({ statusLine: 'HTTP/1.1 204 No Content', responseHeaders: {} }); }
      const name = Object.keys(headers).find(k => k.toLowerCase() === 'content-security-policy') || 'Content-Security-Policy';
      headers[name] = [...[].concat(headers[name] || []), may ? SANDBOX + ' allow-downloads' : SANDBOX];
      answer({ responseHeaders: headers });
    });
    const may = (permission, address, media) => {
      const site = this.sites.of(address);
      if (!site) return false;
      // An empty list is a picture of the screen, asked for the old way. The screen is for our own Chat only.
      if (permission === 'media') return site.media && media.length > 0 && media.every(m => m === 'audio' || m === 'video');
      return permission === 'speaker-selection' ? site.media : permission === 'fullscreen' || permission === 'clipboard-sanitized-write';
    };
    s.setPermissionRequestHandler((wc, permission, answer, d) => answer(may(permission, d.requestingUrl || '', d.mediaTypes || [])));
    s.setPermissionCheckHandler((wc, permission, origin, d) => may(permission, (d && d.requestingUrl) || origin || '', d && d.mediaType ? [d.mediaType] : []));
    s.setDisplayMediaRequestHandler((q, answer) => { this.app.log('web: the screen was refused'); answer(null); });
    s.on('will-download', (e, item, wc) => {
      const address = item.getURL(), name = item.getFilename(), tab = wc && this.#tabOf(wc), site = tab ? this.sites.of(wc.getURL()) || this.sites.of(address) : null;      // a new window that is a file has no page yet
      e.preventDefault();
      this.app.emptyDrop();
      if (!site || !site.download) return this.#downloadOff(site);
      if (!/^blob:/i.test(address) && !this.sites.of(address)) return this.#downloadOff(site);
      again(s, address, wc).then(f => { if (f && this.#tabs.includes(tab)) this.#took(site, name, f.bytes); }, () => {});
    });
    ipcMain.on('wc-dialog', (e, kind, text) => { this.#ask(e.sender, e.senderFrame, kind === 'confirm', String(text)).then(yes => { try { e.returnValue = yes; } catch { /* the page has gone */ } }); });
    ipcMain.on('wc-upload-stopped', e => { if (e.senderFrame && this.#has(e.sender)) this.#uploadOff(this.sites.of(e.senderFrame.url)); });
  }

  // alert and confirm of the page in front, as the engine shows them: its text, OK, Cancel. The title says which website speaks: the host of the
  // page's real origin (a page that a site made itself has none in its address), else of the site that the administrator listed.
  #host(wc, frame) {
    const tab = this.#tabOf(wc), site = tab && this.sites.get(tab.site), a = parseAddress((frame && frame.origin) || '') || parseAddress((site && site.url) || '');
    return a ? a.host : '';
  }
  #mayAsk(wc) { const front = this.front; return !!front && front.webContents === wc && this.app.calm(); }
  async #ask(wc, frame, confirm, text) {
    const tab = this.#tabOf(wc), title = this.#host(wc, frame);
    if (this.#talk || !tab || !title || !tab.questions.may || !this.#mayAsk(wc)) return false;
    const stop = new AbortController(), gone = () => stop.abort();
    this.#talk = { wc, stop };
    tab.questions.asked();
    wc.once('destroyed', gone);
    try {
      const r = await dialog.showMessageBox(this.app.window(), { type: 'none', title, message: text.slice(0, 2000), buttons: confirm ? ['OK', 'Cancel'] : ['OK'], defaultId: 0, cancelId: confirm ? 1 : 0, noLink: true, signal: stop.signal });
      return r.response === 0 && !stop.signal.aborted;
    } catch { return false; } finally { this.#talk = null; if (!wc.isDestroyed()) wc.off('destroyed', gone); }
  }
  // Something of ours came to the front, or the window went away: the site's question goes, and the site hears no.
  look() { if (this.#talk && !this.#mayAsk(this.#talk.wc)) this.#talk.stop.abort(); }

  #has(wc) { return this.#tabs.some(t => t.views.some(v => v.webContents === wc)); }
  has(wc) { return !!wc && this.#has(wc); }
  #tabOf(wc) { return this.#tabs.find(t => t.views.some(v => v.webContents === wc)); }
  #siteOfFrame(d) { return this.sites.of((d.frame && d.frame.url) || d.referrer || '') || (d.webContents ? this.sites.of(d.webContents.getURL()) : null); }

  // Only ever a host name: an address carries names and tokens.
  // A frame inside a page is refused without a word: nobody asked for it.
  #blocked(address, main) { const a = parseAddress(address); this.app.log(main ? 'web: blocked' : 'web: a frame was refused'); if (a && main) this.app.tell({ type: 'blocked', host: a.host }); }
  #uploadOff(site) { this.app.log('web: an upload was refused'); this.app.tell({ type: 'upload-off', site: site ? site.id : '' }); }
  #downloadOff(site) { this.app.log('web: a download was refused'); this.app.tell({ type: 'download-off', site: site ? site.id : '' }); }
  #took(site, name, bytes) { this.app.log('web: a file for the Desk'); this.app.tell({ type: 'download', site: site.id, name: fileName(name) }, bytes); }

  // A link that names its target a file: without the tick the page has lost the right to save it, and says nothing.
  fileLink(frame) { const site = this.sites.of(frame.url); if (!site || !site.download) this.#downloadOff(site); }

  // A file a page made itself (preload-common.js).
  pageFile(wc, frame, name, bytes) {
    const site = this.sites.of(frame.url) || this.sites.of(originOf(frame.origin));
    if (!site || !site.download) return this.#downloadOff(site);
    if (bytes) this.#took(site, name, bytes);
  }

  setSites(list) {
    if (!this.sites.set(list)) return false;
    for (const t of [...this.#tabs]) if (!this.sites.get(t.site)) this.close(t.site);
    this.filter.recheck();
    if (this.#tabs.length) this.#said = '';      // a Desk that loaded again hears what is open
    this.#changed();
    return true;
  }

  // One tab for each site; a site that is open already comes to the front as it was. Returns '' or why not.
  open(id) {
    const site = this.sites.get(id);
    if (!site) { this.app.log('web: that site is not on the list'); return 'not_listed'; }
    if (!this.sites.of(site.url)) { this.app.log('web: that site is never allowed'); return 'never_allowed'; }
    this.shown = true;
    if (!this.#tabs.some(t => t.site === id)) {
      const tab = { site: id, views: [], questions: new Questions() };
      this.#tabs.push(tab);
      const view = this.#view(tab);
      const wc = view.webContents;
      this.#ready(wc, true).then(() => { if (!wc.isDestroyed()) wc.loadURL(site.url).catch(() => {}); });
    }
    this.activate(id);
    return '';
  }

  #view(tab, given) {
    const view = new WebContentsView({ ...(given || {}), webPreferences: { ...((given && given.webPreferences) || {}), session: this.session, sandbox: true, contextIsolation: true, nodeIntegration: false, nodeIntegrationInSubFrames: true,
      webSecurity: true, focusOnNavigation: false, plugins: false, safeDialogs: true, disableBlinkFeatures: 'FileSystemAccess,FileSystemAccessLocal,DocumentPictureInPictureAPI' } });
    tab.views.push(view);
    const wc = view.webContents;
    wc.opened = !!given;
    wc.setWebRTCIPHandlingPolicy('disable_non_proxied_udp');
    wc.files = new Files(wc, {
      pdf: true,
      locks: LOCKS,
      may: address => { const site = this.sites.of(address); if (site && site.download) return true; this.#downloadOff(site); return false; },
      file: f => { const site = this.sites.of(f.address); if (site) this.#took(site, f.name, f.bytes); },
      failed: () => this.app.log('web: a file did not come through'),
      chooser: fill => this.#choose(wc, fill),
      lost: () => { this.app.log('web: a page was closed, its file questions could not be watched'); this.#drop(view); },
    });
    const stay = e => { if (e.url !== 'about:blank' && e.url !== 'about:srcdoc' && !/^blob:/i.test(e.url) && !this.sites.of(e.url)) { e.preventDefault(); this.#blocked(e.url, e.isMainFrame); } };
    wc.on('will-frame-navigate', stay);
    wc.on('will-redirect', stay);
    wc.on('will-attach-webview', e => e.preventDefault());
    wc.setWindowOpenHandler(d => {
      // A payment or sign-in page the site opens: over its own page, in its tab.
      if (d.url && d.url !== 'about:blank' && !this.sites.of(d.url)) { this.#blocked(d.url, true); return { action: 'deny' }; }
      if (tab.views.length >= 5) return { action: 'deny' };
      return { action: 'allow', createWindow: options => { const v = this.#view(tab, options); this.#ready(v.webContents); this.#changed(); return v.webContents; } };
    });
    wc.on('before-input-event', (e, input) => this.app.onKey(wc, e, input));
    wc.on('input-event', (e, input) => { if (/^(?:mouseDown|touchStart|pointerDown)$/.test(input.type)) tab.questions.clicked(); });
    wc.on('render-process-gone', () => { this.app.log('web: a page ended by itself'); this.#drop(view); });
    wc.on('destroyed', () => this.#forget(view));
    // A video fills the site's own area, not the screen: with the tabs gone, a site could pass for the Desk.
    wc.on('leave-html-full-screen', () => this.app.fit());
    wc.on('page-title-updated', () => this.#changed());
    wc.on('content-bounds-updated', e => e.preventDefault());
    return view;
  }
  #ready(wc, blank) { return wc.files.start(blank).catch(() => { this.app.log('web: a page was closed, its file questions could not be watched'); if (!wc.isDestroyed()) wc.close(); }); }

  #choose(wc, fill) {
    const tab = this.#tabOf(wc), site = tab && (this.sites.of(wc.getURL()) || this.sites.get(tab.site));
    if (!site || !site.upload) return this.#uploadOff(site);
    this.#wants = { wc, fill, site: site.id, at: Date.now() };
    if (this.#given && Date.now() - this.#given.at < GIVEN_FOR) return this.#hand();
    this.app.log('web: a page asks for a file');
  }
  // A file the person picked from Drive, for the page that asks or for the next one that will. Returns '' or why it was not taken;
  // the answer waits until the page that asks has it.
  give(name, bytes) {
    const asks = this.#wants && !this.#wants.wc.isDestroyed() && Date.now() - this.#wants.at < GIVEN_FOR;
    if (!asks && this.#tabs.length && !this.#tabs.some(t => (this.sites.get(t.site) || {}).upload)) { this.#uploadOff(this.sites.get(this.#active)); return 'upload_off'; }
    this.#given = { name: fileName(name), bytes, at: Date.now() };
    return asks ? this.#hand() : '';
  }
  async #hand() {
    const file = this.#given, to = this.#wants;
    this.#given = this.#wants = null;
    const site = this.sites.get(to.site);
    if (!site || !site.upload) { this.#uploadOff(site); return 'upload_off'; }
    let timer;
    const ok = await Promise.race([to.fill(file).catch(() => false), new Promise(done => { timer = setTimeout(done, HAND_MOST, false); })]);
    clearTimeout(timer);
    if (!ok) { this.app.log('web: a file could not be given'); return 'failed'; }
    this.app.log('web: a file was given to a website');
    this.app.tell({ type: 'uploaded', site: to.site, name: file.name, size: file.bytes.length });
    return '';
  }

  activate(id) { if (id && !this.#tabs.some(t => t.site === id)) return; this.#active = id; this.#wants = null; this.#changed(); }
  // The tiles, then the open sites in their order, round.
  step(by) { const all = ['', ...this.#tabs.map(t => t.site)]; this.activate(all[(all.indexOf(this.#active) + by + all.length) % all.length]); }
  show() { this.shown = true; this.#changed(); }
  hide() { this.shown = false; this.#changed(); }

  // The view in front in a tab: the page a site opened last, else the site itself.
  get front() { const t = this.#tabs.find(x => x.site === this.#active); return this.shown && t && t.views.length ? t.views[t.views.length - 1] : null; }
  get views() { return this.#tabs.flatMap(t => t.views); }
  get state() { return { active: this.#active, tabs: this.#tabs.map(t => ({ id: t.site, name: (this.sites.get(t.site) || {}).name || '' })), sites: this.sites.list.map(({ id, name }) => ({ id, name })) }; }

  // The x on a tab: the page a site opened first, then the site.
  close(id) {
    const tab = this.#tabs.find(t => t.site === id);
    if (tab) { if (tab.views.length > 1 && this.sites.get(id)) this.#drop(tab.views[tab.views.length - 1]); else for (const v of [...tab.views]) this.#drop(v); }
  }
  #drop(view) { const wc = view.webContents; this.#forget(view); if (wc && !wc.isDestroyed()) { wc.files.end(); wc.close({ waitForBeforeUnload: false }); } }
  #forget(view) {
    const at = this.#tabs.findIndex(t => t.views.includes(view));
    if (at < 0) return;
    const tab = this.#tabs[at];
    this.app.removeView(view);
    tab.views.splice(tab.views.indexOf(view), 1);
    if (!tab.views.length) { this.#tabs.splice(at, 1); if (!this.#tabs.length) this.shown = false;      // the last one: the Desk is in front again, as it does itself
      if (this.#active === tab.site) this.#active = (this.#tabs[at] || this.#tabs[at - 1] || { site: '' }).site; }
    this.#changed();
  }
  #said = '';
  #changed() {
    this.app.layout();
    this.look();
    const tabs = this.#tabs.map(t => ({ site: t.site, active: t.site === this.#active })), now = JSON.stringify(tabs);
    if (now !== this.#said) { this.#said = now; this.app.tell({ type: 'tabs', tabs }); }
  }

  // The sign-out, a pause, the end: every page goes, then every trace in memory.
  async wipe() {
    this.shown = false;
    this.#given = this.#wants = null;
    for (const v of this.views) this.#drop(v);
    this.sites.clear();
    this.filter.closeAll();
    const s = this.session;
    if (!s) return;
    this.#file = this.#file.then(() => Promise.allSettled([s.clearData(), s.clearStorageData(), s.clearCache(), s.clearAuthCache(), s.clearHostResolverCache(), s.closeAllConnections()]));
    await this.#file;
  }
  answer(info) { return this.filter.answer(info); }
}

module.exports = { Outside };
