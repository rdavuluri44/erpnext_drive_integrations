// Files on their way through a page area, without the disk: through the engine's own developer interface, from inside this program
// (no port). What a server sends as a file is read as a stream into memory and the engine's download is ended before it begins; the
// file chooser of an outside website never opens. Needs an Electron WebContents; the rules it asks are in core.js and web.js.
'use strict';
const { nameFrom, originOf } = require('./core.js');
const { isFileAnswer } = require('./web.js');

const FILE_MOST = 500 * 1024 * 1024;      // bytes kept in memory for one file

// ask: may(address) -> whether a file from there is taken (else it is refused); what it says comes back with that file, as file's second value; pdf: a PDF is a file too; locks: a script that every frame runs first; file({name, bytes, address}); failed();
// chooser(fill) -> only for outside websites: a page wants a file; fill({name, bytes}) gives it one; lost(): the interface is gone.
class Files {
  #d; #ask; #gone = false;
  #stop = null; #anew = null; #armed = false;
  constructor(wc, ask) {
    this.#d = wc.debugger;
    this.#ask = ask;
    this.wc = wc;
    this.#d.on('message', (e, method, p, session) => { this.#heard(method, p, session || undefined).catch(() => {}); });
    // A page that closes ends it too: only one that is still there afterwards goes on without it.
    this.#d.on('detach', () => setImmediate(() => { if (!this.#gone && !wc.isDestroyed() && !this.#d.isAttached()) ask.lost(); }));
    wc.once('destroyed', () => { this.#gone = true; });
  }
  // blank: a new area without a page answers no question before it has one. Not for a page that another one opened: it has its own.
  async start(blank) {
    if (blank) await this.wc.loadURL('about:blank');
    if (this.wc.isDestroyed()) return;
    if (!this.#d.isAttached()) this.#d.attach('1.3');
    const stopped = new Promise((ok, no) => { this.#stop = no; });
    try { await Promise.race([this.#arm(undefined), stopped]); } catch (e) { if (!this.#anew) throw e; await this.#anew; }
    this.#armed = true;
  }
  // A page load that begins while the watch is being set up holds it back until it is over, and that load waits for the watch (outside.js):
  // a watch that begins now is not held back.
  hurry() {
    if (this.#armed || this.#anew || !this.#stop || this.wc.isDestroyed()) return;
    this.#anew = (async () => { this.#d.detach(); this.#d.attach('1.3'); await this.#arm(undefined); })();
    this.#anew.catch(() => {});
    this.#stop(new Error('anew'));
  }
  end() { this.#gone = true; }
  #send(method, params, session) { return this.#d.sendCommand(method, params || {}, session); }

  // A frame of another site is an area of its own in there, and waits until it is armed too.
  async #arm(session) {
    await this.#send('Page.enable', {}, session);
    if (this.#ask.locks) await this.#send('Page.addScriptToEvaluateOnNewDocument', { source: this.#ask.locks, runImmediately: true }, session);
    if (this.#ask.chooser) await this.#send('Page.setInterceptFileChooserDialog', { enabled: true }, session);
    await this.#send('Fetch.enable', { patterns: [{ requestStage: 'Response', resourceType: 'Document' }] }, session);
    await this.#send('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: true, flatten: true, filter: [{ type: 'browser', exclude: true }, { type: 'tab', exclude: true }, {}] }, session);
  }

  async #heard(method, p, session) {
    if (method === 'Target.attachedToTarget') {
      // A frame that is not armed stays where it is, waiting, and shows nothing. A worker waits too, also one that is left out of the
      // filter, and then for ever: it is only let go.
      if (p.targetInfo.type === 'iframe' || p.targetInfo.type === 'page') await this.#arm(p.sessionId);
      await this.#send('Runtime.runIfWaitingForDebugger', {}, p.sessionId);
    } else if (method === 'Page.fileChooserOpened') {
      if (p.backendNodeId) this.#ask.chooser(file => this.#fill(p.backendNodeId, file, session));
    } else if (method === 'Fetch.requestPaused') {
      await this.#answer(p, session);
    }
  }

  async #answer(p, session) {
    const headers = Object.fromEntries((p.responseHeaders || []).map(h => [h.name.toLowerCase(), h.value])), address = p.request.url;
    const ok = p.responseStatusCode >= 200 && p.responseStatusCode < 300 && p.responseStatusCode !== 204;
    if (!ok || !isFileAnswer(headers, this.#ask.pdf)) { await this.#send('Fetch.continueRequest', { requestId: p.requestId }, session); return; }
    let bytes = null;
    const may = this.#ask.may(address);
    try { if (may) bytes = await this.#read(p.requestId, session);
      // One that broke off ends like a whole one; its length says so.
      if (bytes && headers['content-length'] && !headers['content-encoding'] && bytes.length < Number(headers['content-length'])) bytes = null; } finally { await this.#send('Fetch.failRequest', { requestId: p.requestId, errorReason: 'Aborted' }, session).catch(() => {}); }
    if (!may) return;
    if (bytes) this.#ask.file({ name: nameFrom(headers['content-disposition'], address), bytes, address }, may); else this.#ask.failed();
  }

  async #read(requestId, session) {
    const parts = [];
    let size = 0, stream;
    try {
      ({ stream } = await this.#send('Fetch.takeResponseBodyAsStream', { requestId }, session));
      for (;;) {
        const r = await this.#send('IO.read', { handle: stream, size: 1 << 20 }, session);
        const part = Buffer.from(r.data, r.base64Encoded ? 'base64' : 'utf8');
        size += part.length;
        if (size > FILE_MOST) return null;
        parts.push(part);
        if (r.eof) return Buffer.concat(parts);
      }
    } catch { return null; } finally { if (stream) this.#send('IO.close', { handle: stream }, session).catch(() => {}); }
  }

  // The file becomes the field's own, made inside the page: the page never learns of a path, and there is none.
  async #fill(node, { name, bytes }, session) {
    const { object } = await this.#send('DOM.resolveNode', { backendNodeId: node }, session);
    const call = (code, ...args) => this.#send('Runtime.callFunctionOn', { objectId: object.objectId, functionDeclaration: code, arguments: args.map(value => ({ value })), returnByValue: true, userGesture: true }, session);
    const STEP = 3 << 20;
    await call('function(){this.__parts=[]}');
    for (let at = 0; at < bytes.length; at += STEP)
      await call('function(b){const t=atob(b),u=new Uint8Array(t.length);for(let i=0;i<t.length;i++)u[i]=t.charCodeAt(i);this.__parts.push(u)}', bytes.subarray(at, at + STEP).toString('base64'));
    const { result } = await call(`function(name){const t=new DataTransfer();t.items.add(new File(this.__parts,name));delete this.__parts;this.files=t.files;
      this.dispatchEvent(new Event('input',{bubbles:true,composed:true}));this.dispatchEvent(new Event('change',{bubbles:true}));return this.files.length}`, name);
    return result.value === 1;
  }
}

// Whatever else becomes a download (the engine's own PDF reader, Alt+click, a picture named as a file): it is ended, and the address is
// asked again by us, into memory. Its few bytes on the way are in our own folder, never in the person's, and go at once.
async function again(session, address, from) {
  if (/^blob:/i.test(address)) {
    const wanted = originOf(address);
    for (const frame of from.mainFrame.framesInSubtree) {
      if (frame.origin !== wanted) continue;
      const text = await frame.executeJavaScript(`fetch(${JSON.stringify(address)}).then(r=>r.blob()).then(b=>new Promise(d=>{const r=new FileReader();r.onload=()=>d(r.result);r.onerror=()=>d('');r.readAsDataURL(b)}),()=>'')`).catch(() => '');
      if (text) return { bytes: Buffer.from(String(text).slice(String(text).indexOf(',') + 1), 'base64'), address, headers: {} };
    }
    return null;
  }
  const r = await session.fetch(address, { credentials: 'include' });
  if (!r.ok) return null;
  const parts = [];
  let size = 0;
  for await (const part of r.body || []) { size += part.length; if (size > FILE_MOST) return null; parts.push(part); }
  return { bytes: Buffer.concat(parts), address: r.url || address, headers: Object.fromEntries(r.headers) };
}

module.exports = { Files, again, FILE_MOST };
