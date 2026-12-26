// The node (wc-node.exe): the private network, LocalSend's helper, the calls' relay and the viewing. We talk to it in JSON lines on
// its stdin and stdout and nowhere else; its end of stdin is its life line, so it ends when we do, however we end (CONTRACT.md 1).
'use strict';
const path = require('node:path');
const crypto = require('node:crypto');
const { spawn } = require('node:child_process');
const { nodeHello, parseNodeLine, restartPause } = require('./core.js');
const { cleanEnv, up } = require('./win.js');

const LINE_MOST = 64 * 1024, WAITING_MOST = 1000;
const secret = () => crypto.randomBytes(32).toString('hex');

// events: ports({proxy, helper, calls, password, token, callPassword}) or ports(null) as soon as it is gone; says(line); ended(seconds
// until it should be started again); log(text).
class Node {
  #run = null; #failures = 0;
  constructor({ config, program, args = [], stateDir, deviceName, downloadsDir, events }) { Object.assign(this, { config, program, args, stateDir, deviceName, downloadsDir, events }); }

  start() {
    if (this.#run) return;
    const run = { password: secret(), token: secret(), callPassword: secret(), connectedAt: 0, over: false };
    this.#run = run;
    const end = () => { if (run.over) return; run.over = true; clearTimeout(run.kill); this.#ended(run); };
    try { run.process = spawn(this.program, this.args, { cwd: path.dirname(this.program), env: cleanEnv(), windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'] }); } catch { setImmediate(end); return; }
    run.gone = new Promise(done => run.process.once('close', done).once('error', done));
    run.process.on('error', () => { this.events.log('node: did not start'); end(); });
    run.process.on('close', end);
    run.process.stdin.on('error', () => {});
    let kept = [], size = 0, skipping = false;      // the rest of a line that is too long
    run.process.stdout.on('data', block => {
      for (let at = 0; at < block.length;) {
        const line = block.indexOf(10, at), piece = block.subarray(at, line < 0 ? undefined : line);
        at = line < 0 ? block.length : line + 1;
        if (!skipping) { kept.push(piece); size += piece.length; }
        if (size > LINE_MOST) { kept = []; size = 0; skipping = true; }
        if (line < 0) continue;
        if (!skipping) this.#line(run, Buffer.concat(kept).toString('utf8'));
        kept = []; size = 0; skipping = false;
      }
    });
    // Its door is closed or it is ending; without a door it is of no use.
    run.process.stdout.on('end', () => { run.kill = setTimeout(() => run.process.kill(), 3000); });
    this.#say(run, nodeHello(this.config, { proxy_password: run.password, helper_token: run.token, call_password: run.callPassword, state_dir: this.stateDir, device_name: this.deviceName, downloads_dir: this.downloadsDir }));
  }

  #say(run, line) { const s = run.process.stdin; if (s.writable && s.writableLength < WAITING_MOST * 1024) s.write(line + '\n'); }

  #line(run, text) {
    if (run !== this.#run) return;
    const line = parseNodeLine(text);
    if (!line) return;
    if (line.t === 'ports') { this.events.ports({ proxy: line.proxy, helper: line.helper, calls: line.calls, password: run.password, token: run.token, callPassword: run.callPassword }); return; }
    if (line.t === 'state' && line.state === 'connected' && !run.connectedAt) run.connectedAt = up();
    this.events.says(line);
  }

  #ended(run) {
    if (run !== this.#run) return;
    this.#run = null;
    this.events.ports(null);      // at once: another program could take the port over and be offered the password
    if (run.connectedAt && up() - run.connectedAt > 60000) this.#failures = 0;
    this.events.log('node: ended by itself');
    this.events.ended(restartPause(this.#failures++));
  }

  send(message) { if (this.#run) this.#say(this.#run, JSON.stringify(message)); }

  // Every sign-out gives the calls a new password; it comes back for the next person's Chat, '' without calls.
  signedOut() {
    const run = this.#run;
    if (!run) return '';
    if (!this.config.call_server) { this.send({ t: 'signed_out' }); return ''; }
    run.callPassword = secret();
    this.send({ t: 'signed_out', call_password: run.callPassword });
    return run.callPassword;
  }

  async stop() {
    const run = this.#run;
    if (!run) return;
    this.#run = null;
    run.over = true;
    this.events.ports(null);
    if (!run.process || run.process.pid === undefined) return;
    run.process.stdin.end();
    const late = setTimeout(() => run.process.kill(), 3000);
    await run.gone;
    clearTimeout(late);
    clearTimeout(run.kill);
  }
}

module.exports = { Node };
