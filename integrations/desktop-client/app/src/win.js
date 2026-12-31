// What only Windows can say or do, through its own programs, and the log. Without Electron.
'use strict';
const fs = require('node:fs');
const crypto = require('node:crypto');
const path = require('node:path');
const os = require('node:os');
const { spawn, execFile } = require('node:child_process');
const { weakensUs } = require('./core.js');

const SYSTEM = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32');
const up = () => os.uptime() * 1000;      // milliseconds since Windows started, sleep included
const cleanEnv = () => Object.fromEntries(Object.entries(process.env).filter(([k]) => !weakensUs(k)));

// data\app.log, 1 MB and the one before it. Never a secret, a host, a path or a person: the callers use fixed words.
class Log {
  static MOST = 1 << 20;
  constructor(folder, heard = () => {}) { this.file = path.join(folder, 'app.log'); this.heard = heard; }
  write(text) {
    this.heard(text);
    const two = n => String(n).padStart(2, '0'), d = new Date();
    const line = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())} ${String(text).replace(/[\0-\x1F\x7F]/g, ' ').slice(0, 500)}\r\n`;
    try {
      if (fs.existsSync(this.file) && fs.statSync(this.file).size > Log.MOST) { fs.rmSync(this.file + '.1', { force: true }); fs.renameSync(this.file, this.file + '.1'); }
      fs.appendFileSync(this.file, line);
    } catch { /* the program goes on without a log */ }
  }
}

// The end of a long file as text, '' without one.
function lastOf(file, most) {
  try { const f = fs.openSync(file, 'r'); try { const { size } = fs.fstatSync(f), b = Buffer.alloc(Math.min(size, most)); return b.toString('utf8', 0, fs.readSync(f, b, 0, b.length, size - b.length)); } finally { fs.closeSync(f); } } catch { return ''; }
}
// A small file as text, or null: missing, or longer than it can rightly be.
function readWhole(file, most) {
  try { if (fs.statSync(file).size > most) return null; return fs.readFileSync(file, 'utf8'); } catch { return null; }
}
// The program's settings, read once: {text, sum}. sum: the SHA-256 of the file's bytes as they lie there, as sha256sum and certutil give it, also of a file that
// cannot be used; 'missing' without a file, 'unreadable' for one that Windows does not give. text: as readWhole.
function settings(file, most) {
  try {
    const bytes = fs.readFileSync(file);
    return { text: bytes.length > most ? null : bytes.toString('utf8'), sum: crypto.createHash('sha256').update(bytes).digest('hex') };
  } catch (e) { return { text: null, sum: e && e.code === 'ENOENT' ? 'missing' : 'unreadable' }; }
}
// One line of the log at every start: which program with which settings, so that a check can tell what it looks at.
const thisSystem = (version, sum) => `this system: ${version}, settings ${sum}`;
// Never half of it: the new file takes the old one's place in one step.
function writeWhole(file, text) {
  try { fs.writeFileSync(file + '.new', text); fs.renameSync(file + '.new', file); return true; } catch { return false; }
}

// Each on its own: one that something holds keeps no other. Gives how many stay.
function emptyFolder(folder, remove = f => fs.rmSync(f, { force: true, recursive: true })) {
  let names = [], stay = 0;
  try { names = fs.readdirSync(folder); } catch { /* it is not there */ }
  for (const n of names) try { remove(path.join(folder, n)); } catch { stay++; }
  return stay;
}

// A program of ours without a window. done(code) once; -1 when it did not start. It lives on when we end: the updater waits for that.
function runQuietly(program, args, done) {
  let over = false;
  const end = code => { if (!over) { over = true; done(code); } };
  try {
    const p = spawn(program, args, { cwd: path.dirname(program), env: cleanEnv(), windowsHide: true, detached: true, stdio: 'ignore' });
    p.on('error', () => end(-1));
    p.on('exit', code => end(code === null ? -1 : code));
    p.unref();
  } catch { end(-1); }
}

// Asks the updater to switch. It answers with a line for yes, and waits then for us to end; or it ends by itself: no(code). Without any
// answer within the limit it is ended: it has changed nothing yet. The limit counts the seconds in which the PC is awake. Gives a function
// that ends the updater; after it neither yes nor no is called. For 10 seconds after its yes the updater still changes nothing.
const YES = /^\{"result":"yes"\}\s*$/m;
function askToSwitch(program, args, limit, yes, no) {
  let over = false, said = '', timer = null, p = null, left = Math.ceil(limit / 1000);
  const end = (what, ...more) => { if (!over) { over = true; clearInterval(timer); what(...more); } };
  const stop = () => { end(() => {}); if (p) p.kill(); };
  try {
    p = spawn(program, args, { cwd: path.dirname(program), env: { ...cleanEnv(), WC_UPDATE_ANSWER: '1' }, windowsHide: true, detached: true, stdio: ['ignore', 'pipe', 'ignore'] });
    // Its line may have come in this very moment, or while the PC slept: that is read first.
    timer = setInterval(() => { if (--left <= 0) setImmediate(() => { if (!over) { stop(); no(-1); } }); }, 1000);
    p.stdout.on('data', d => { said = (said + d).slice(-4096); if (YES.test(said)) end(yes); });
    p.on('error', () => end(no, -1));
    p.on('close', code => end(no, code === null ? -1 : code));      // not "exit": a line may still be on its way
  } catch { end(no, -1); }
  return stop;
}

// 'on', 'off', 'none' (no Bluetooth in this PC) or 'unknown' (Windows does not say: then nothing is shown).
const RADIO = `$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation\`1'})[0]
$t=$as.MakeGenericMethod([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]).Invoke($null,@([Windows.Devices.Radios.Radio]::GetRadiosAsync()))
if(-not $t.Wait(5000)){exit 1}
$b=@($t.Result|Where-Object{$_.Kind -eq 'Bluetooth'})
if(-not $b.Count){'none'}elseif(@($b|Where-Object{$_.State -eq 'On'}).Count){'on'}else{'off'}`;
const bluetooth = () => new Promise(done => {
  execFile(path.join(SYSTEM, 'WindowsPowerShell', 'v1.0', 'powershell.exe'), ['-NoProfile', '-NonInteractive', '-Command', RADIO], { windowsHide: true, timeout: 15000, env: cleanEnv() },
    (error, out) => { const said = String(out || '').trim(); done(!error && ['on', 'off', 'none'].includes(said) ? said : 'unknown'); });
});

// Asks Windows to lock. Whether it did, Windows says by its own event (see app.js).
const lock = () => runQuietly(path.join(SYSTEM, 'rundll32.exe'), ['user32.dll,LockWorkStation'], () => {});

const today = () => { const d = new Date(), two = n => String(n).padStart(2, '0'); return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`; };

// The mark "nobody's data is wanted here": made at a sign-out, gone once somebody is in the Desk again. A start that finds it deletes what the engine
// kept for our sites, before the engine opens it: also what a sign-out had no time for. Returns whether something of a person may still be there.
const markOf = data => path.join(data, 'signed-out');
const markOut = data => {
  // On the disk before anything goes on: the PC may be switched off right after.
  try { const f = fs.openSync(markOf(data), 'w'); try { fs.writeSync(f, '1'); fs.fsyncSync(f); } finally { fs.closeSync(f); } return true; } catch { return false; }
};
const markIn = data => { try { fs.rmSync(markOf(data), { force: true }); } catch { /* then the next start begins with a sign-in */ } };
const marked = data => fs.existsSync(markOf(data));
function clearLeft(data, log = () => {}) {
  const kept = path.join(data, 'browser', 'Partitions', 'desk'), remove = d => { try { fs.rmSync(d, { recursive: true, force: true, maxRetries: 8 }); } catch (e) { log(`files: something of the last person stays, ${e.code}`); } };
  // Versions before 27 December 2026 kept what pages loaded, opened files too.
  if (fs.existsSync(markOf(data))) remove(kept); else for (const d of ['Cache', 'Code Cache']) remove(path.join(kept, d));
  return fs.existsSync(kept);
}

// Whether a process of ours still runs; signal 0 only asks.
function alive(pid) {
  if (!(pid > 0)) return false;
  try { process.kill(pid, 0); return true; } catch (e) { return e.code !== 'ESRCH'; }
}

module.exports = { alive, markOut, markIn, marked, clearLeft, up, cleanEnv, Log, lastOf, readWhole, settings, thisSystem, writeWhole, emptyFolder, runQuietly, askToSwitch, bluetooth, lock, today };
